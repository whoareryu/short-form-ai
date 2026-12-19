"""로컬 LLM(Ollama) 호출과 작업별 라우팅, GPU 잠금 재진입. 가짜 HTTP만 쓰고 실제 Ollama는 부르지 않는다."""

import base64
import fcntl
import json
import os
import subprocess
import threading

import httpx
import pytest

from llm import LlmError, LlmOutputError, judge_mood, judge_speech, split_shorts, tasks
from llm import local
from llm.local import run_local
from runner.gpu_lock import gpu_lock

SEGMENTS = [{"segment_id": f"s{i}", "start": i * 10.0, "end": i * 10.0 + 9.0, "text": f"문장 {i}"} for i in range(6)]


class FakePost:
    """httpx.post 대신 요청을 기록하고 정해진 답(모델 content 문자열, 예외, httpx.Response)을 차례로 돌려준다."""

    def __init__(self, *answers, check_lock=None):
        self.answers = list(answers)
        self.calls = []
        self.check_lock = check_lock

    def __call__(self, url, *, json, timeout):
        self.calls.append({"url": url, "body": json, "timeout": timeout})
        if self.check_lock:
            self.check_lock()
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        content = answer if isinstance(answer, str) else _json(answer)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}},
                              request=httpx.Request("POST", url))


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _held_by_someone(path) -> bool:
    """다른 열린 파일로 잠금을 잡아 본다. 같은 프로세스여도 flock은 파일 열기마다 따로라 잡혀 있으면 실패한다."""
    fd = os.open(path, os.O_RDONLY | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


@pytest.fixture(autouse=True)
def no_route(monkeypatch):
    monkeypatch.delenv("CUTPICK_LLM_ROUTE", raising=False)  # 기본 라우팅(conftest는 모두 claude로 둔다)
    monkeypatch.delenv("CUTPICK_LLM_LOCAL_URL", raising=False)
    monkeypatch.delenv("CUTPICK_LLM_LOCAL_MODEL", raising=False)


def test_local_request_is_ollama_chat_json_without_tools():
    post = FakePost({"mood": "fun"})
    assert run_local("자막 데이터", "지시", post=post) == {"mood": "fun"}
    call = post.calls[0]
    assert call["url"] == "http://127.0.0.1:11434/api/chat"
    body = call["body"]
    assert body["model"] == "qwen3.5:9b"
    assert body["messages"] == [{"role": "system", "content": "지시"}, {"role": "user", "content": "자막 데이터"}]
    assert body["format"] == "json" and body["think"] is False and body["stream"] is False
    assert body["keep_alive"] == 0
    assert body["options"] == {"temperature": 0.2, "num_ctx": 16384}
    assert "tools" not in body
    assert call["timeout"] == 180


def test_local_call_adds_no_llm_cost():
    """로컬 Ollama는 과금이 없어 complete의 llm_cost_usd에 더하지 않는다."""
    from llm.claude_cli import take_llm_cost

    take_llm_cost()
    run_local("p", "s", post=FakePost({"mood": "fun"}))
    assert take_llm_cost() == 0.0


def test_local_url_and_model_come_from_env(monkeypatch):
    monkeypatch.setenv("CUTPICK_LLM_LOCAL_URL", "http://127.0.0.1:9999/")
    monkeypatch.setenv("CUTPICK_LLM_LOCAL_MODEL", "qwen3.5:27b")
    post = FakePost({"ok": True})
    run_local("p", "s", post=post)
    assert post.calls[0]["url"] == "http://127.0.0.1:9999/api/chat"
    assert post.calls[0]["body"]["model"] == "qwen3.5:27b"


def test_images_go_to_user_message_as_base64():
    data = base64.b64encode(b"jpeg").decode()
    content = [{"type": "text", "text": "사진 1"},
               {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
               {"type": "text", "text": "JSON만"}]
    post = FakePost({"ok": True})
    run_local(content, "s", post=post)
    user = post.calls[0]["body"]["messages"][1]
    assert user == {"role": "user", "content": "사진 1\nJSON만", "images": [data]}


@pytest.mark.parametrize("error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_connection_error_and_timeout_are_llm_errors(error):
    with pytest.raises(LlmError, match="로컬 LLM 호출 실패") as info:
        run_local("p", "s", post=FakePost(error))
    assert not isinstance(info.value, LlmOutputError)  # 실행 실패라 다시 묻지 않는다


def test_http_error_is_llm_error():
    res = httpx.Response(500, text="model not found", request=httpx.Request("POST", "http://x/api/chat"))
    with pytest.raises(LlmError, match="HTTP 500") as info:
        run_local("p", "s", post=FakePost(res))
    assert not isinstance(info.value, LlmOutputError)


def test_non_json_answer_is_output_error():
    with pytest.raises(LlmOutputError):
        run_local("p", "s", post=FakePost("그냥 문장"))


def test_local_call_holds_gpu_lock(gpu_lock_path):
    seen = []
    post = FakePost({"ok": True}, check_lock=lambda: seen.append(_held_by_someone(gpu_lock_path)))
    run_local("p", "s", post=post)
    assert seen == [True]
    assert not _held_by_someone(gpu_lock_path)  # 끝나면 놓는다


def test_local_call_inside_worker_lock_does_not_deadlock(gpu_lock_path):
    # 작업자는 처리기 전체를 gpu_lock 안에서 돌린다. 그 안의 로컬 호출이 같은 잠금을 다시 잡아도 멈추지 않는다
    result, outer_still_held = [], []

    def job():
        with gpu_lock():
            result.append(run_local("p", "s", post=FakePost({"ok": True})))
            outer_still_held.append(_held_by_someone(gpu_lock_path))  # 안쪽이 끝나도 바깥 잠금은 남는다

    t = threading.Thread(target=job, daemon=True)
    t.start()
    t.join(5)
    assert not t.is_alive()
    assert result == [{"ok": True}] and outer_still_held == [True]
    assert not _held_by_someone(gpu_lock_path)


def test_other_process_waits_for_local_call(gpu_lock_path):
    # devlog처럼 다른 프로세스는 로컬 호출이 끝날 때까지 GPU를 잡지 못한다
    probe = ("import fcntl, os, sys; fd = os.open(sys.argv[1], os.O_RDONLY | os.O_CREAT)\n"
             "try:\n    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); print('free')\n"
             "except BlockingIOError:\n    print('busy')")
    seen = []
    post = FakePost({"ok": True}, check_lock=lambda: seen.append(subprocess.run(
        ["python3", "-c", probe, str(gpu_lock_path)], capture_output=True, text=True).stdout.strip()))
    run_local("p", "s", post=post)
    assert seen == ["busy"]


def test_default_routes_follow_user_decision():
    assert {t: tasks.route(t) for t in tasks.ROUTE_DEFAULTS} == {
        "speech": "local", "mood": "local", "compose": "local", "stickers": "local",
        "split": "claude", "scenes": "claude", "caption": "claude", "diary": "claude"}


@pytest.mark.parametrize("value, expected", [
    ("split=local", {"split": "local", "scenes": "claude", "mood": "local"}),
    ("claude", {"split": "claude", "scenes": "claude", "mood": "claude"}),
    ("local, split=claude", {"split": "claude", "scenes": "local", "mood": "local"}),
    ("", {"split": "claude", "scenes": "claude", "mood": "local"}),
])
def test_route_setting(monkeypatch, value, expected):
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", value)
    assert {t: tasks.route(t) for t in expected} == expected


@pytest.mark.parametrize("value", ["split=ollama", "cut=local", "api", "split="])
def test_bad_route_setting_is_an_error_not_a_guess(monkeypatch, value):
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", value)
    with pytest.raises(LlmError, match="CUTPICK_LLM_ROUTE"):
        tasks.route("split")


def _never_run(*a, **k):
    raise AssertionError("claude -p를 부르면 안 된다")


def test_mood_and_speech_go_local_by_default(monkeypatch):
    post = FakePost({"speech": True}, {"mood": "serious"})
    monkeypatch.setattr(local, "run_local", lambda p, s: run_local(p, s, post=post))
    assert judge_speech(SEGMENTS, run=_never_run) is True
    assert judge_mood(SEGMENTS, run=_never_run) == "serious"
    assert len(post.calls) == 2


def test_local_bad_answer_is_asked_once_more(monkeypatch):
    post = FakePost("{}", {"mood": "fun"})
    monkeypatch.setattr(local, "run_local", lambda p, s: run_local(p, s, post=post))
    assert judge_mood(SEGMENTS, run=_never_run) == "fun"
    assert len(post.calls) == 2


def test_split_goes_to_claude_by_default(monkeypatch):
    monkeypatch.setattr(local, "run_local", _never_run)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    answer = {"shorts": [{"title": "a", "hook_title": "훅", "segment_ids": ["s0", "s1"]},
                         {"title": "b", "hook_title": "훅", "segment_ids": ["s3", "s4"]}]}
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        out = {"type": "result", "subtype": "success", "is_error": False, "result": _json(answer)}
        return subprocess.CompletedProcess(command, 0, stdout=_json(out), stderr="")

    assert [s.segment_ids for s in split_shorts(SEGMENTS, run=run)] == [["s0", "s1"], ["s3", "s4"]]
    assert calls[0][:2] == ["claude", "-p"] and "--bare" in calls[0]  # API 키 경로


def test_split_without_api_key_fails_clearly_and_never_uses_login(monkeypatch):
    monkeypatch.setattr(local, "run_local", _never_run)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CUTPICK_LLM_AUTH", raising=False)  # 로그인 기본이어도
    with pytest.raises(LlmError, match="ANTHROPIC_API_KEY"):
        split_shorts(SEGMENTS, run=_never_run)


def test_split_can_be_switched_to_local(monkeypatch):
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", "split=local")
    answer = {"shorts": [{"title": "a", "hook_title": "훅", "segment_ids": ["s0", "s1"]},
                         {"title": "b", "hook_title": "훅", "segment_ids": ["s3", "s4"]}]}
    post = FakePost(answer)
    monkeypatch.setattr(local, "run_local", lambda p, s: run_local(p, s, post=post))
    assert len(split_shorts(SEGMENTS, run=_never_run)) == 2
    assert len(post.calls) == 1


def test_split_repair_applies_to_local_answers(monkeypatch):
    """보정은 백엔드와 상관없이 응답에 걸린다: 로컬 응답의 15초 미만·문자열 강조도 다시 묻지 않고 고친다."""
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", "split=local")
    answers = [{"shorts": [{"title": "t", "hook_title": "훅", "segment_ids": ["s0"], "emphasis": {"s0": "문장"}},
                           {"title": "t", "hook_title": "훅", "segment_ids": ["s4", "s5"]}]}]
    calls = []
    monkeypatch.setattr(local, "run_local", lambda prompt, system: calls.append(1) or answers.pop(0))
    shorts = split_shorts(SEGMENTS, run=lambda *a, **k: pytest.fail("claude를 부르면 안 된다"))
    assert [s.segment_ids for s in shorts] == [["s0", "s1"], ["s4", "s5"]]
    assert shorts[0].emphasis == {"s0": ["문장"]}
    assert len(calls) == 1
