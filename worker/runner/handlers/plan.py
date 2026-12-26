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

payload에 숏폼 지시 문장(prompt)이 있으면 구간 나누기·장면 고르기에 넘기고 결과에 prompt_note를 더한다. 주인공이
정해져 있으면 faces.json으로 문장마다 주인공이 화면에 나온 비율(on_screen)을 함께 넘긴다. 지시 원문은 로그에 쓰지 않는다
(docs/design/prompt-shorts.md).

faces.json이 있으면 지시와 상관없이 문장마다 주인공이 아닌 얼굴이 크게 나온 비율(stranger_face)과 누구든 얼굴
클로즈업 비율(close_up)을 넘긴다. stranger_face가 0.3 이상인 문장이 든 구간은 피하라는 권고이고(카드 재생성에서
CUTPICK_BLOCK_STRANGER_FACE=1이면 그런 숏폼을 버린다), close_up은 첫 장면 권고다(docs/design/worker-llm.md 7장). 로고는 찾는 모델이 없어 다루지 않는다.
"""

import bisect
import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

from llm import (LlmError, LlmOutputError, PromptNote, SceneCandidate, ShortPlan, judge_mood, judge_speech,
                 pick_scenes_noted, pick_stickers, split_shorts_noted)
from llm.caption import ShortPosts
from llm.claude_cli import Runner
from faces.reframe import reframe_keys
from faces.timeline import is_protagonist
from faces.tracks import SAMPLE_FPS as FACE_FPS
from llm.tasks import MAX_SHORT_SECONDS, MIN_SHORT_SECONDS, SHORT_SILENT_NOTE, Segment
from media.probe import MediaInfo, probe
from plan.end_card import end_card_text
from plan.silent import MAX_SHORT, SAMPLE_FPS, candidates, extract_frames, read_samples
from plan.subtitles import chunk_sentence
from render.overlays import STICKER_TAGS, subtitle_fits
from runner.handlers.preprocess import FACES_ARTIFACT
from runner.io import download_source, get_artifact
from runner.jobs import Context, Job, Retryable
from stt.whisper import Word

log = logging.getLogger(__name__)

STYLE_BY_MOOD = {"serious": "full_subtitle", "fun": "highlight"}
# 자막은 한 구절 한 줄(한글 2~6어절 안팎)로 말과 함께 자주 바꾼다. 컷 대신 글자로 리듬을 만든다(docs/design/worker-llm.md 7장).
# 한 줄은 16자 안이면서 렌더 글꼴로 잰 폭도 화면 안이어야 한다(subtitle_fits)
SUBTITLE_LINES = 1
FILTER_BY_MOOD = {"serious": None, "fun": "warm"}  # 색감 프리셋(render/luts.py)
STT_ARTIFACT = "analysis/stt.json"
# 스티커 고정 자리(화면 비율, 그림 가운데)와 크기: 훅 띠(160~460px) 아래 오른쪽. 179px 그림이 y 467~646에 놓여
# 16:9 가로 원본의 앞 화면(y 656~)에 걸치지 않는다(얼굴을 가리지 않게, 눈 확인 docs/review-verification/worker-style-assets.md)
STICKER_X, STICKER_Y, STICKER_SCALE = 0.8, 0.29, 0.7
# 리프레이밍·세로 원본은 영상이 화면을 채워 얼굴이 훅 띠 아래까지 오므로 자막 띠(980~1120) 바로 위로 내린다.
# 179px 그림이 y 780~959, x 749~928에 놓여 눈높이 띠(620~720)·자막(그림자 포함 약 985~)과 겹치지 않고 안전 영역 안이다
# (2026-12-27 릴스 자막 배치 가이드, 그전 0.62는 자막이 1460에 있을 때 자리)
STICKER_Y_FULL = 0.453
STICKER_MERGE_GAP = 2.0  # 같은 태그가 이 초 안에 다시 뜨면 하나로 이어 깜빡이지 않게 한다
# 문장 시간 합 / 원본 길이가 이보다 작으면 말 영상이 아니다. 실제 말 영상 3개는 0.77~0.80, 음악 가사 영상은 0.33,
# 주변 소리만 있는 영상은 0.03이었다(docs/design/worker-silent-plan.md 1장). 가사는 LLM 판정이 거른다.
MIN_SPEECH_SHARE = 0.2
# 주인공이 아닌 얼굴 상자 높이가 화면 높이의 이 비율 이상이면 크게 나왔다고 친다(1080p에서 약 160px). 동의를 확인할 수
# 없는 얼굴이 크게 나온 구간을 피하라고 구간 고르기에 알린다(docs/design/worker-llm.md 7장)
BIG_FACE_HEIGHT = 0.15
# 누구든 얼굴 상자 높이가 화면의 이 비율 이상이면 말하는 얼굴 클로즈업으로 친다(첫 장면 권고). 지난 판정에서 첫 장면이
# 얼굴 클로즈업이라 지적된 구간의 첫 문장은 0.57, 지적 없는 구간은 0~0.03이었고 0.2~0.3 사이에서 값이 같았다
CLOSE_UP_HEIGHT = 0.25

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


def silent_shorts(src: Path, end_card: str, run: Runner,
                  prompt: str | None = None) -> tuple[list[dict[str, Any]], PromptNote | None]:
    """후보 장면의 대표 프레임을 Claude가 보고 고른 숏폼과 지시 노트. 훅 제목·자막은 없다.

    영상이 짧거나 후보 장면 길이 합이 15초보다 짧으면 Claude 없이 영상 앞 60초를 숏폼 1개로 쓴다(지시가 있으면 unmet).
    """
    bright, motion, shift = read_samples(src)
    cuts = candidates(bright, motion, shift)
    note = None
    if sum(e - s for s, e in cuts) < MIN_SHORT_SECONDS:
        picked = [[(0.0, min(len(bright) / SAMPLE_FPS, MAX_SHORT))]]
        if prompt:
            note = PromptNote(status="unmet", note=SHORT_SILENT_NOTE)
    else:
        with tempfile.TemporaryDirectory(prefix="cutpick-scenes-") as tmp:
            frames = extract_frames(src, cuts, Path(tmp))
            scenes = [SceneCandidate(at=s, seconds=e - s, image=f) for (s, e), f in zip(cuts, frames)]
            picks, note = _llm(lambda: pick_scenes_noted(scenes, prompt=prompt, run=run))
        for i, p in enumerate(picks, 1):
            if prompt:  # 이유가 지시 내용을 옮겨 적을 수 있어 지시가 있으면 남기지 않는다
                log.info("무음 숏폼 %d 장면 %s", i, p.scenes)
            else:
                log.info("무음 숏폼 %d 장면 %s: %s", i, p.scenes, p.reason)
        picked = [[cuts[n - 1] for n in p.scenes] for p in picks]
    return [{"short_id": f"short-{i}", "title": f"장면 모음 {i}", "style": "highlight",
             "start": short[0][0], "end": short[-1][1],
             "edl": {"version": 1, "cuts": [{"start": s, "end": e} for s, e in short], "subtitles": [],
                     "hook_title": None, "end_card": end_card}}
            for i, short in enumerate(picked, start=1)], note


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


def _ask_llm(segments: list[Segment], run: Runner, prompt: str | None = None,
             on_screen: dict[str, float] | None = None,
             stranger_face: dict[str, float] | None = None,
             close_up: dict[str, float] | None = None) -> tuple[list[ShortPlan], str, PromptNote | None] | None:
    """말 영상이면 (숏폼 구간, 분위기, 지시 노트), 노래 가사·의미 없는 조각이면 None."""
    def ask():
        if not judge_speech(segments, run=run):
            return None
        plans, note = split_shorts_noted(segments, prompt=prompt, on_screen=on_screen,
                                         stranger_face=stranger_face, close_up=close_up, run=run)
        return plans, judge_mood(segments, run=run), note
    return _llm(ask)


def load_faces(ctx: Context) -> dict | None:
    """analysis/faces.json. 없으면(얼굴 모델 설치 전) None이다."""
    with tempfile.TemporaryDirectory(prefix="cutpick-plan-") as tmp:
        try:
            path = get_artifact(ctx, FACES_ARTIFACT, Path(tmp) / "faces.json")
        except FileNotFoundError:
            return None
        return json.loads(path.read_text(encoding="utf-8"))


def on_screen_share(doc: dict, segments: list[Segment], person_ids: list[str],
                    track_ids: list[str] = ()) -> dict[str, float]:
    """segment_id -> 그 문장 시간 동안 주인공 트랙이 보이는 비율(0~1, 소수 둘째 자리).

    주인공 판정은 흐림·리프레이밍과 같은 `is_protagonist`(계약 3장). faces.json 표본 간격(0.2초)마다 주인공 트랙이
    처음~마지막 표본 사이에 걸치면 보인다고 친다(리프레이밍 `_center`와 같은 기준)."""
    people, own = set(person_ids), set(track_ids)
    spans = [(min(b[0] for b in t["boxes"]), max(b[0] for b in t["boxes"])) for t in doc.get("tracks", [])
             if t["boxes"] and is_protagonist(t, people, own)]
    step = 1 / (doc.get("sample_fps") or FACE_FPS)
    out = {}
    for s in segments:
        times = [round(s.start + k * step, 4) for k in range(max(1, int((s.end - s.start) / step + 1e-9)))]
        seen = sum(any(a <= t <= b for a, b in spans) for t in times)
        out[s.segment_id] = round(seen / len(times), 2)
    return out


def stranger_face_share(doc: dict, segments: list[Segment], person_ids: list[str],
                        track_ids: list[str] = ()) -> dict[str, float]:
    """segment_id -> 그 문장 시간 동안 주인공이 아닌 얼굴이 크게(상자 높이 BIG_FACE_HEIGHT 이상) 보이는 비율(0~1).

    주인공 판정은 `is_protagonist`. 주인공을 정하지 않았으면 원본에서 가장 오래 나온 인물(보통 원작자)을 주인공으로
    친다. 이름 없는 트랙(person_id null)은 주인공이 아니다."""
    tracks = [t for t in doc.get("tracks", []) if t["boxes"]]
    people, own = set(person_ids), set(track_ids)
    if not (people or own):
        seen: dict[str, int] = {}
        for t in tracks:
            if t.get("person_id") is not None:
                seen[t["person_id"]] = seen.get(t["person_id"], 0) + len(t["boxes"])
        people = {max(seen, key=seen.get)} if seen else set()
    times = [b[0] for t in tracks if not is_protagonist(t, people, own) for b in t["boxes"] if b[4] >= BIG_FACE_HEIGHT]
    return _box_share(doc, segments, times)


def close_up_share(doc: dict, segments: list[Segment]) -> dict[str, float]:
    """segment_id -> 그 문장 시간 동안 누구든(주인공 포함) 얼굴 상자 높이가 CLOSE_UP_HEIGHT 이상인 비율(0~1).
    말하는 얼굴만 화면을 채운 첫 장면을 피하라는 권고에 쓴다."""
    times = [b[0] for t in doc.get("tracks", []) for b in t["boxes"] if b[4] >= CLOSE_UP_HEIGHT]
    return _box_share(doc, segments, times)


def _box_share(doc: dict, segments: list[Segment], box_times: list[float]) -> dict[str, float]:
    """문장마다 faces.json 표본 간격으로 본 시각 중 box_times의 상자가 반 간격 안에 있는 비율(소수 둘째 자리)."""
    box_times = sorted(box_times)
    step = 1 / (doc.get("sample_fps") or FACE_FPS)
    half = step / 2 + 1e-6
    out = {}
    for s in segments:
        times = [s.start + k * step for k in range(max(1, int((s.end - s.start) / step + 1e-9)))]
        hit = 0
        for t in times:
            i = bisect.bisect_left(box_times, t - half)
            hit += i < len(box_times) and box_times[i] <= t + half
        out[s.segment_id] = round(hit / len(times), 2)
    return out


def add_reframe(ctx: Context, payload: dict, shorts: list[dict[str, Any]], info: MediaInfo,
                faces: dict | None = None) -> list[dict[str, Any]]:
    """숏폼마다 EDL reframe를 채운다. 꺼졌거나 주인공이 없거나 세로 원본이면 faces.json을 받지도 않는다.

    faces는 이미 받은 faces.json이다(지시의 주인공 화면 비율에 쓴 것). 없으면 여기서 받는다."""
    ids = payload.get("protagonist_person_ids") or []
    track_ids = payload.get("protagonist_track_ids") or []  # 예전 payload는 키가 없다(계약 3장)
    if not (payload.get("reframe_enabled") and (ids or track_ids)) or info.width * 16 <= info.height * 9:
        return shorts
    doc = faces if faces is not None else load_faces(ctx)
    if doc is None:
        return shorts  # 얼굴 모델 설치 전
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


def _with_note(result: dict[str, Any], prompt: str | None, note: PromptNote | None) -> dict[str, Any]:
    """지시가 있고 노트가 있으면 결과에 prompt_note를 더한다. 로그에는 지시 글자 수와 status만 쓴다."""
    if prompt:
        log.info("숏폼 지시 %d자, 노트 %s", len(prompt), note.status if note else "없음")
        if note is not None:
            result["prompt_note"] = note.model_dump()
    return result


def handle_plan(job: Job, ctx: Context, *, run: Runner = subprocess.run) -> dict[str, Any]:
    payload = job.payload
    prompt = (payload.get("prompt") or "").strip() or None  # 옛 payload는 키가 없다(계약 3장)
    card = payload.get("end_card") or {}
    end_card = end_card_text(card.get("channel_name"), card.get("video_url"))
    segments = []
    if payload.get("media_kind") == "speech":
        segments = [Segment(**s) for s in payload.get("transcript", []) if s.get("text", "").strip()]

    def silent() -> dict[str, Any]:
        shorts, note = silent_shorts(src, end_card, run, prompt)
        return _with_note({"shorts": add_reframe(ctx, payload, shorts, info)}, prompt, note)

    with tempfile.TemporaryDirectory(prefix="cutpick-plan-") as tmp:
        src = download_source(ctx, Path(tmp) / "source")
        info = probe(src)
        # 무음 영상, 받아쓰기 거르기에서 모두 빠졌거나 남은 문장이 너무 드문 경우
        if not segments or _speech_share(segments, info.duration) < MIN_SPEECH_SHARE:
            return silent()
        stt = load_stt(ctx) or {}  # LLM 비용을 쓰기 전에 받는다
        faces, on_screen, stranger, close_up = None, None, None, None
        ids, track_ids = payload.get("protagonist_person_ids") or [], payload.get("protagonist_track_ids") or []
        try:
            faces = load_faces(ctx)
            if faces is not None:
                stranger = stranger_face_share(faces, segments, ids, track_ids)
                close_up = close_up_share(faces, segments)
                if prompt and (ids or track_ids):
                    on_screen = on_screen_share(faces, segments, ids, track_ids)
        except (ValueError, KeyError, TypeError, IndexError) as e:  # 깨진 faces.json(JSON 오류 포함)
            log.warning("faces.json을 읽지 못해 얼굴 비율 없이 고른다: %s", type(e).__name__)
            faces, on_screen, stranger, close_up = None, None, None, None
        picked = _ask_llm(segments, run, prompt, on_screen, stranger, close_up)
        if picked is None:  # 노래 가사나 의미 없는 조각
            return silent()
    plans, mood, note = picked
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
            for cue in chunk_sentence(s.text, s.start, s.end, words, max_lines=SUBTITLE_LINES, fits=subtitle_fits,
                                      emphasis=plan.emphasis.get(s.segment_id, [])):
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
    return _with_note({"shorts": place_stickers(add_reframe(ctx, payload, shorts, info, faces), info)}, prompt, note)
