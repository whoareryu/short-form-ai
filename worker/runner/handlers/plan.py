"""plan 처리기: 자막을 LLM으로 숏폼 구간으로 나누고 EDL을 만든다(docs/design/worker-runner.md 4장)."""

import subprocess
from typing import Any

from llm import LlmError, LlmOutputError, judge_mood, split_shorts
from llm.claude_cli import Runner
from llm.tasks import Segment
from runner.jobs import Context, Job, Retryable

STYLE_BY_MOOD = {"serious": "full_subtitle", "fun": "highlight"}


def handle_plan(job: Job, ctx: Context, *, run: Runner = subprocess.run) -> dict[str, Any]:
    payload = job.payload
    if payload.get("media_kind") != "speech":
        raise ValueError("무음 영상 plan 미구현")
    segments = [Segment(**s) for s in payload.get("transcript", []) if s.get("text", "").strip()]
    by_id = {s.segment_id: s for s in segments}
    try:
        plans = split_shorts(segments, run=run)
        mood = judge_mood(segments, run=run)
    except LlmOutputError:
        raise  # LLM 모듈이 이미 한 번 다시 물었다. 같은 입력이면 같은 결과라 재시도하지 않는다
    except LlmError as e:
        raise Retryable(f"LLM 실행 실패: {e}") from e

    shorts = []
    for i, plan in enumerate(plans, start=1):
        picked = [by_id[sid] for sid in plan.segment_ids]
        start, end = picked[0].start, picked[-1].end
        subtitles = [
            {"start": max(0.0, s.start - start), "end": min(end, s.end) - start, "text": s.text[:500]}
            for s in picked
            if min(end, s.end) > s.start
        ]
        shorts.append({
            "short_id": f"short-{i}",
            "title": plan.title,
            "style": STYLE_BY_MOOD[mood],
            "start": start,
            "end": end,
            "edl": {"version": 1, "cuts": [{"start": start, "end": end}], "subtitles": subtitles},
        })
    return {"shorts": shorts}
