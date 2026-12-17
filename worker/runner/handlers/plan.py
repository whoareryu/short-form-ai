"""plan 처리기: 자막에서 홍보용 숏폼 구간을 LLM으로 고르고 EDL을 만든다(docs/design/worker-mac-pipeline.md 5장).

무음 영상, 받아쓴 문장이 모두 걸러졌거나 원본 길이에 비해 너무 드문 말 영상, LLM이 노래 가사·의미 없는 조각으로
판정한 말 영상은 후보 장면의 대표 프레임을 Claude에게 보여 고른다(docs/design/worker-silent-plan.md).

자막은 analysis/stt.json의 단어 시각으로 두 줄 이하 조각으로 나눈다. 자막 검토에서 고친 문장과
stt.json이 없는 옛 프로젝트는 문장 시간 범위를 글자 수 비율로 나눈다. 조각마다 낱말 시각(word_times, 출력 기준 초)을
함께 넣는다(하이라이트 자막용, docs/design/worker-style-assets.md 2.3).

리프레이밍이 켜져 있고 주인공이 있으면 숏폼마다 analysis/faces.json으로 EDL reframe(주인공 얼굴을 따라가는 크롭 키)를
채운다. 맞지 않는 숏폼과 faces.json이 없는 경우는 빈 목록이다(docs/design/worker-reframe.md 4.1).

재미(fun) 숏폼은 LLM이 고른 자막 조각에 스티커를 붙인다(그 조각 시각, 고정 자리). LLM이 실패하면 스티커 없이 간다
(docs/design/worker-style-assets.md 4장).

말 영상 숏폼마다 받아쓰기 발췌와 훅 제목으로 글(post: 제목, 캡션, 해시태그)을 따로 묻는다. 실패하면 글 없이 간다
(docs/design/worker-llm.md 6장). 실행 실패가 한 번 나면 남은 숏폼은 묻지 않는다(plan 기한). 무음 방식 숏폼에는 글을
붙이지 않는다.
"""

import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

from llm import (LlmError, LlmOutputError, SceneCandidate, ShortPlan, judge_mood, judge_speech, pick_scenes,
                 pick_stickers, split_shorts)
from llm.caption import ShortPosts
from llm.claude_cli import Runner
from faces.reframe import reframe_keys
from llm.tasks import MAX_SHORT_SECONDS, MIN_SHORT_SECONDS, Segment
from media.probe import MediaInfo, probe
from plan.end_card import end_card_text
from plan.silent import MAX_SHORT, SAMPLE_FPS, candidates, extract_frames, read_samples
from plan.subtitles import chunk_sentence
from render.overlays import STICKER_TAGS
from runner.handlers.preprocess import FACES_ARTIFACT
from runner.io import download_source, get_artifact
from runner.jobs import Context, Job, Retryable
from stt.whisper import Word

log = logging.getLogger(__name__)

STYLE_BY_MOOD = {"serious": "full_subtitle", "fun": "highlight"}
FILTER_BY_MOOD = {"serious": None, "fun": "warm"}  # 색감 프리셋(render/luts.py)
STT_ARTIFACT = "analysis/stt.json"
# 스티커 고정 자리(화면 비율, 그림 가운데)와 크기: 훅 띠(160~460px) 아래 오른쪽. 179px 그림이 y 467~646에 놓여
# 16:9 가로 원본의 앞 화면(y 656~)에 걸치지 않는다(얼굴을 가리지 않게, 눈 확인 docs/review-verification/worker-style-assets.md)
STICKER_X, STICKER_Y, STICKER_SCALE = 0.8, 0.29, 0.7
# 리프레이밍·세로 원본은 영상이 화면을 채워 얼굴이 훅 띠 아래까지 오므로 자막(SUB_TOP 1280px) 바로 위로 내린다
STICKER_Y_FULL = 0.62
STICKER_MERGE_GAP = 2.0  # 같은 태그가 이 초 안에 다시 뜨면 하나로 이어 깜빡이지 않게 한다
# 문장 시간 합 / 원본 길이가 이보다 작으면 말 영상이 아니다. 실제 말 영상 3개는 0.77~0.80, 음악 가사 영상은 0.33,
# 주변 소리만 있는 영상은 0.03이었다(docs/design/worker-silent-plan.md 1장). 가사는 LLM 판정이 거른다.
MIN_SPEECH_SHARE = 0.2

SttIndex = dict[str, tuple[str, list[Word]]]  # segment_id -> (stt 원문, 단어)


def load_stt(ctx: Context, *, transport: httpx.BaseTransport | None = None) -> SttIndex | None:
    """analysis/stt.json을 읽는다. 없으면(file:// 파일 없음, http 404) None이다.

    5xx와 연결 오류는 runner.io가 Retryable로 바꾼다. 그 밖의 4xx(403 등)는 그대로 실패한다.
    """
    with tempfile.TemporaryDirectory(prefix="cutpick-plan-") as tmp:
        try:
            path = get_artifact(ctx, STT_ARTIFACT, Path(tmp) / "stt.json", transport=transport)
        except FileNotFoundError:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    return {s["segment_id"]: (s["text"], [Word(w["start"], w["end"], w["text"]) for w in s["words"]])
            for s in data["segments"]}


def silent_shorts(src: Path, end_card: str, run: Runner) -> list[dict[str, Any]]:
    """후보 장면의 대표 프레임을 Claude가 보고 고른 숏폼. 훅 제목·자막은 없다.

    영상이 짧거나 후보 장면 길이 합이 15초보다 짧으면 Claude 없이 영상 앞 60초를 숏폼 1개로 쓴다.
    """
    bright, motion, shift = read_samples(src)
    cuts = candidates(bright, motion, shift)
    if sum(e - s for s, e in cuts) < MIN_SHORT_SECONDS:
        picked = [[(0.0, min(len(bright) / SAMPLE_FPS, MAX_SHORT))]]
    else:
        with tempfile.TemporaryDirectory(prefix="cutpick-scenes-") as tmp:
            frames = extract_frames(src, cuts, Path(tmp))
            scenes = [SceneCandidate(at=s, seconds=e - s, image=f) for (s, e), f in zip(cuts, frames)]
            picks = _llm(lambda: pick_scenes(scenes, run=run))
        for i, p in enumerate(picks, 1):
            log.info("무음 숏폼 %d 장면 %s: %s", i, p.scenes, p.reason)
        picked = [[cuts[n - 1] for n in p.scenes] for p in picks]
    return [{"short_id": f"short-{i}", "title": f"장면 모음 {i}", "style": "highlight",
             "start": short[0][0], "end": short[-1][1],
             "edl": {"version": 1, "cuts": [{"start": s, "end": e} for s, e in short], "subtitles": [],
                     "hook_title": None, "end_card": end_card}}
            for i, short in enumerate(picked, start=1)]


def _speech_share(segments: list[Segment], duration: float) -> float:
    if duration <= 0:
        return 1.0  # 길이를 모르면 문장만 보고 말 영상으로 둔다
    return sum(max(0.0, s.end - s.start) for s in segments) / duration


def _llm(call):
    try:
        return call()
    except LlmOutputError:
        raise  # LLM 모듈이 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
    except LlmError as e:
        raise Retryable(f"LLM 실행 실패: {e}") from e


def _ask_llm(segments: list[Segment], run: Runner) -> tuple[list[ShortPlan], str] | None:
    """말 영상이면 (숏폼 구간, 분위기), 노래 가사·의미 없는 조각이면 None."""
    def ask():
        if not judge_speech(segments, run=run):
            return None
        return split_shorts(segments, run=run), judge_mood(segments, run=run)
    return _llm(ask)


def add_reframe(ctx: Context, payload: dict, shorts: list[dict[str, Any]], info: MediaInfo) -> list[dict[str, Any]]:
    """숏폼마다 EDL reframe를 채운다. 꺼졌거나 주인공이 없거나 세로 원본이면 faces.json을 받지도 않는다."""
    ids = payload.get("protagonist_person_ids") or []
    track_ids = payload.get("protagonist_track_ids") or []  # 예전 payload는 키가 없다(계약 3장)
    if not (payload.get("reframe_enabled") and (ids or track_ids)) or info.width * 16 <= info.height * 9:
        return shorts
    with tempfile.TemporaryDirectory(prefix="cutpick-plan-") as tmp:
        try:
            path = get_artifact(ctx, FACES_ARTIFACT, Path(tmp) / "faces.json")
        except FileNotFoundError:
            return shorts  # 얼굴 모델 설치 전
        doc = json.loads(path.read_text(encoding="utf-8"))
    for short in shorts:
        short["edl"]["reframe"] = reframe_keys(doc, ids, short["edl"]["cuts"], info.width, info.height, track_ids)
        log.info("%s 리프레이밍 키 %d개", short["short_id"], len(short["edl"]["reframe"]))
    return shorts


def merge_stickers(stickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """시작 시각 순으로 놓고, 바로 앞 스티커와 태그가 같고 틈이 STICKER_MERGE_GAP 이하면 앞 것을 늘린다."""
    merged: list[dict[str, Any]] = []
    for st in sorted(stickers, key=lambda s: s["start"]):
        prev = merged[-1] if merged else None
        if prev and prev["tag"] == st["tag"] and st["start"] - prev["end"] <= STICKER_MERGE_GAP:
            prev["end"] = max(prev["end"], st["end"])
        else:
            merged.append(dict(st))
    return merged


def place_stickers(shorts: list[dict[str, Any]], info: MediaInfo) -> list[dict[str, Any]]:
    """영상이 화면을 채우는 숏폼(리프레이밍, 세로 원본)은 스티커를 자막 바로 위 자리로 옮긴다."""
    portrait = info.width * 16 <= info.height * 9
    for short in shorts:
        if portrait or short["edl"].get("reframe"):
            for st in short["edl"].get("stickers") or []:
                st["y"] = STICKER_Y_FULL
    return shorts


def handle_plan(job: Job, ctx: Context, *, run: Runner = subprocess.run) -> dict[str, Any]:
    payload = job.payload
    card = payload.get("end_card") or {}
    end_card = end_card_text(card.get("channel_name"), card.get("video_url"))
    segments = []
    if payload.get("media_kind") == "speech":
        segments = [Segment(**s) for s in payload.get("transcript", []) if s.get("text", "").strip()]
    with tempfile.TemporaryDirectory(prefix="cutpick-plan-") as tmp:
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        # 무음 영상, 받아쓰기 거르기에서 모두 빠졌거나 남은 문장이 너무 드문 경우
        if not segments or _speech_share(segments, info.duration) < MIN_SPEECH_SHARE:
            return {"shorts": add_reframe(ctx, payload, silent_shorts(src, end_card, run), info)}
        stt = load_stt(ctx) or {}  # LLM 비용을 쓰기 전에 받는다
        picked = _ask_llm(segments, run)
        if picked is None:  # 노래 가사나 의미 없는 조각
            return {"shorts": add_reframe(ctx, payload, silent_shorts(src, end_card, run), info)}
    plans, mood = picked
    by_id = {s.segment_id: s for s in segments}
    posts = ShortPosts(run)

    shorts = []
    for i, plan in enumerate(plans, start=1):
        picked = [by_id[sid] for sid in plan.segment_ids]
        # 숏폼 1개 모드는 문장 길이를 검사하지 않으므로 여기서 60초로 자른다
        start, end = picked[0].start, min(picked[-1].end, picked[0].start + MAX_SHORT_SECONDS)
        length = end - start
        subtitles = []
        for s in picked:
            stt_text, words = stt.get(s.segment_id, (None, None))
            if stt_text is None or stt_text.strip() != s.text.strip():
                words = None  # 고친 문장은 단어 시각과 맞지 않는다
            for cue in chunk_sentence(s.text, s.start, s.end, words, emphasis=plan.emphasis.get(s.segment_id, [])):
                # 출력 영상 기준 초. 숏폼 범위 밖으로 나간 단어 시각은 자른다
                cue_start, cue_end = max(0.0, cue.start - start), min(length, cue.end - start)
                if cue_end > cue_start:
                    clip = lambda t: min(max(t - start, cue_start), cue_end)  # noqa: E731
                    times = [[clip(a), clip(b)] for a, b in cue.word_times]
                    subtitles.append({"start": cue_start, "end": cue_end, "text": cue.text,
                                      "emphasis_words": cue.emphasis_words,
                                      # 낱말 하나에 공백이 든 경우처럼 개수가 어긋나면 비운다(render가 풀자막으로 그린다)
                                      "word_times": times if len(times) == len(cue.text.split()) else None})
        stickers = []
        if mood == "fun":
            for p in pick_stickers([c["text"] for c in subtitles], STICKER_TAGS, run=run):
                cue = subtitles[p.cue - 1]
                stickers.append({"tag": p.tag, "start": cue["start"], "end": cue["end"],
                                 "x": STICKER_X, "y": STICKER_Y, "scale": STICKER_SCALE})
            stickers = merge_stickers(stickers)
        short = {
            "short_id": f"short-{i}",
            "title": plan.title,
            "style": STYLE_BY_MOOD[mood],
            "start": start,
            "end": end,
            "edl": {"version": 1, "cuts": [{"start": start, "end": end}], "subtitles": subtitles,
                    "hook_title": plan.hook_title, "end_card": end_card,
                    "stickers": stickers, "filter": FILTER_BY_MOOD[mood]},
        }
        # 60초로 자른 숏폼은 잘린 뒤 문장을 빼고 발췌한다
        post = posts.write(plan.title, plan.hook_title, [s.text for s in picked if s.start < end])
        if post is not None:
            short["post"] = post
        shorts.append(short)
    return {"shorts": place_stickers(add_reframe(ctx, payload, shorts, info), info)}
