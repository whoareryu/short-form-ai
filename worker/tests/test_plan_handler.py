"""plan 처리기 테스트. 가짜 LLM 실행기를 쓴다(실제 API를 부르지 않는다)."""

import json
import subprocess

import pytest

from runner.handlers.plan import handle_plan
from runner.jobs import Context, Job, Retryable

TRANSCRIPT = [
    {"segment_id": "s0", "start": 10.0, "end": 14.0, "text": "첫 문장"},
    {"segment_id": "s1", "start": 14.5, "end": 20.0, "text": "둘째 문장"},
    {"segment_id": "gone", "start": 20.0, "end": 21.0, "text": "  "},  # 사용자가 지운 자막
    {"segment_id": "s2", "start": 30.0, "end": 35.0, "text": "셋째 문장"},
    {"segment_id": "s3", "start": 35.0, "end": 41.0, "text": "넷째 문장"},
]


class FakeRun:
    """claude -p 대신 정해진 응답을 차례로 돌려주고 받은 프롬프트를 기록한다."""

    def __init__(self, *answers, returncode=0):
        self.answers = list(answers)
        self.returncode = returncode
        self.prompts = []

    def __call__(self, command, **kwargs):
        self.prompts.append(kwargs.get("input", ""))
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        stdout = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, self.returncode, stdout=stdout, stderr="")


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


def job(payload):
    return Job("j1", "p1", "plan", 1, payload)


def ctx(j):
    return Context(j, lambda put, get: {})


def run_plan(payload, fake):
    j = job(payload)
    return handle_plan(j, ctx(j), run=fake)


SPLIT = {"shorts": [{"title": "앞", "segment_ids": ["s0", "s1"]}, {"title": "뒤", "segment_ids": ["s2", "s3"]}]}


def test_plan_builds_shorts_and_edl():
    fake = FakeRun(SPLIT, {"mood": "fun"})
    result = run_plan({"media_kind": "speech", "transcript": TRANSCRIPT}, fake)
    first, second = result["shorts"]
    assert first == {
        "short_id": "short-1", "title": "앞", "style": "highlight", "start": 10.0, "end": 20.0,
        "edl": {"version": 1, "cuts": [{"start": 10.0, "end": 20.0}], "subtitles": [
            {"start": 0.0, "end": 4.0, "text": "첫 문장"},
            {"start": 4.5, "end": 10.0, "text": "둘째 문장"},
        ]},
    }
    assert (second["short_id"], second["start"], second["end"]) == ("short-2", 30.0, 41.0)
    assert second["edl"]["subtitles"][-1] == {"start": 5.0, "end": 11.0, "text": "넷째 문장"}
    assert all("gone" not in p for p in fake.prompts)  # 지운 자막은 LLM에 넣지 않는다


def test_serious_mood_uses_full_subtitles():
    result = run_plan({"media_kind": "speech", "transcript": TRANSCRIPT}, FakeRun(SPLIT, {"mood": "serious"}))
    assert {s["style"] for s in result["shorts"]} == {"full_subtitle"}


def test_silent_video_is_not_implemented():
    with pytest.raises(ValueError, match="무음"):
        run_plan({"media_kind": "silent", "transcript": []}, FakeRun())


def test_llm_run_failure_is_retryable():
    with pytest.raises(Retryable):
        run_plan({"media_kind": "speech", "transcript": TRANSCRIPT}, FakeRun(SPLIT, returncode=1))
