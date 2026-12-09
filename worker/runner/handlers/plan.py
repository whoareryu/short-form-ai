"""plan 처리기: 자막에서 홍보용 숏폼 구간을 LLM으로 고르고 EDL을 만든다(docs/design/worker-mac-pipeline.md 5장).

자막은 analysis/stt.json의 단어 시각으로 두 줄 이하 조각으로 나눈다. 자막 검토에서 고친 문장과
stt.json이 없는 옛 프로젝트는 문장 시간 범위를 글자 수 비율로 나눈다.
"""

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx

from llm import LlmError, LlmOutputError, judge_mood, split_shorts
from llm.claude_cli import Runner
from llm.tasks import MAX_SHORT_SECONDS, Segment
from plan.end_card import end_card_text
from plan.subtitles import chunk_sentence
from runner.io import get_artifact
from runner.jobs import Context, Job, Retryable
from stt.whisper import Word

STYLE_BY_MOOD = {"serious": "full_subtitle", "fun": "highlight"}
STT_ARTIFACT = "analysis/stt.json"

SttIndex = dict[str, tuple[str, list[Word]]]  # segment_id -> (stt 원문, 단어)


def load_stt(ctx: Context, *, transport: httpx.BaseTransport | None = None) -> SttIndex | None:
    """analysis/stt.json을 읽는다. 없으면(file:// 파일 없음, http 404) None이다.

    5xx와 연결 오류는 잠깐 뒤 다시 하면 될 수 있어 Retryable이다. 그 밖의 4xx(403 등 서명·권한 문제)는
    다시 해도 같으므로 그대로 실패한다.
    """
    with tempfile.TemporaryDirectory(prefix="cutpick-plan-") as tmp:
        try:
            path = get_artifact(ctx, STT_ARTIFACT, Path(tmp) / "stt.json", transport=transport)
        except FileNotFoundError:
            return None
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None
            if e.response.status_code >= 500:
                raise Retryable(f"stt.json 받기 실패: {e}") from e
            raise
        except httpx.TransportError as e:
            raise Retryable(f"stt.json 받기 실패: {e}") from e
        data = json.loads(path.read_text(encoding="utf-8"))
    return {s["segment_id"]: (s["text"], [Word(w["start"], w["end"], w["text"]) for w in s["words"]])
            for s in data["segments"]}


def handle_plan(job: Job, ctx: Context, *, run: Runner = subprocess.run) -> dict[str, Any]:
    payload = job.payload
    if payload.get("media_kind") != "speech":
        raise ValueError("무음 영상 plan 미구현")
    segments = [Segment(**s) for s in payload.get("transcript", []) if s.get("text", "").strip()]
    by_id = {s.segment_id: s for s in segments}
    stt = load_stt(ctx) or {}  # LLM 비용을 쓰기 전에 받는다
    try:
        plans = split_shorts(segments, run=run)
        mood = judge_mood(segments, run=run)
    except LlmOutputError:
        raise  # LLM 모듈이 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
    except LlmError as e:
        raise Retryable(f"LLM 실행 실패: {e}") from e
    card = payload.get("end_card") or {}
    end_card = end_card_text(card.get("channel_name"), card.get("video_url"))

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
                    subtitles.append({"start": cue_start, "end": cue_end, "text": cue.text,
                                      "emphasis_words": cue.emphasis_words})
        shorts.append({
            "short_id": f"short-{i}",
            "title": plan.title,
            "style": STYLE_BY_MOOD[mood],
            "start": start,
            "end": end,
            "edl": {"version": 1, "cuts": [{"start": start, "end": end}], "subtitles": subtitles,
                    "hook_title": plan.hook_title, "end_card": end_card},
        })
    return {"shorts": shorts}
