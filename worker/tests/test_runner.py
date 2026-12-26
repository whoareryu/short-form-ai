"""폴링 루프 테스트. httpx.MockTransport로 가짜 백엔드를 둔다. 실제 서버는 부르지 않는다."""

import json
import subprocess
import sys
import threading
from pathlib import Path

import httpx
import pytest

from runner.client import JobsClient, LeaseLost
from runner.config import ConfigError, from_env, require_gpu
from runner.jobs import Rejected, Retryable
from runner.loop import Unauthorized, Worker

BASE = "https://api.test"
JOB = {"job_id": "j1", "project_id": "p1", "kind": "plan", "attempt": 1, "payload": {"x": 1},
       "source_url": "https://r2/src?v=1", "lease_expires_at": "2026-01-01T00:00:00Z"}


class FakeServer:
    """경로별 응답을 정해 두고, 받은 요청을 기록한다."""

    def __init__(self, claims=(), complete=None, heartbeat=None):
        self.claims = list(claims)
        self.complete_responses = list(complete or [])
        self.heartbeat = heartbeat or (lambda: httpx.Response(200, json={"job_id": "j1", "lease_expires_at": "x",
                                                                         "source_url": "https://r2/src?v=2"}))
        self.calls: list[tuple[str, dict]] = []
        self.lock = threading.Lock()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["x-worker-token"] == "tok"
        path = req.url.path.removeprefix("/api/v1/internal/jobs")
        body = json.loads(req.content or b"{}")
        with self.lock:
            self.calls.append((path, body))
        if path == "/claim":
            nxt = self.claims.pop(0) if self.claims else None
            return nxt if isinstance(nxt, httpx.Response) else (
                httpx.Response(200, json=nxt) if nxt else httpx.Response(204))
        if path.endswith("/heartbeat"):
            return self.heartbeat()
        if path.endswith("/complete"):
            return self.complete_responses.pop(0) if self.complete_responses else httpx.Response(204)
        if path.endswith("/fail"):
            return httpx.Response(204)
        if path.endswith("/artifact-urls"):
            return httpx.Response(200, json={"put": {n: f"https://r2/put/{n}" for n in body["put"]}, "get": {}})
        raise AssertionError(path)

    def paths(self):
        return [p for p, _ in self.calls]

    def body(self, suffix):
        return next(b for p, b in self.calls if p.endswith(suffix))


def make_worker(server, handler, **kw):
    client = JobsClient(BASE, "tok", "w-1", transport=httpx.MockTransport(server))
    return Worker(client, {"plan": handler}, sleep=lambda s: None, **kw)


def test_no_job_returns_false_and_sends_kinds():
    server = FakeServer()
    assert make_worker(server, lambda j, c: {}).run_once() is False
    assert server.calls == [("/claim", {"worker_id": "w-1", "kinds": ["plan"]})]


def test_success_completes_with_handler_result():
    server = FakeServer(claims=[JOB])
    seen = {}

    def handler(job, ctx):
        seen["payload"], seen["src"] = job.payload, ctx.source_url
        seen["urls"] = ctx.artifact_urls(["shorts/a.mp4"], [])
        return {"shorts": []}

    assert make_worker(server, handler).run_once() is True
    assert seen == {"payload": {"x": 1}, "src": "https://r2/src?v=1",
                    "urls": {"put": {"shorts/a.mp4": "https://r2/put/shorts/a.mp4"}, "get": {}}}
    # LLM을 부르지 않은 작업도 비용 0을 보낸다(계약 4장 선택 키 llm_cost_usd)
    assert server.body("/j1/complete") == {"worker_id": "w-1", "result": {"shorts": [], "llm_cost_usd": 0.0}}
    assert "/j1/fail" not in server.paths()


def _claude_run(cost):
    """claude -p 대신 비용이 적힌 봉투를 돌려주는 가짜 실행기."""
    def run(command, **kwargs):
        envelope = {"type": "result", "subtype": "success", "is_error": False, "result": "{}", "total_cost_usd": cost}
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(envelope), stderr="")
    return run


def test_complete_sends_claude_cost_of_this_job_only(monkeypatch):
    """작업 하나의 claude 호출 비용을 더해 보내고, 다음 작업은 0부터 센다. 실패 응답 봉투의 비용도 센다."""
    from llm.claude_cli import LlmError, run_claude, take_llm_cost

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    run_claude("x", "s", run=_claude_run(9.0), auth="api_key")  # 작업 밖에서 쌓인 값은 보내지 않는다
    server = FakeServer(claims=[JOB, {**JOB, "job_id": "j2"}])

    def handler(job, ctx):
        if job.job_id == "j1":
            run_claude("x", "s", run=_claude_run(0.0123), auth="api_key")
            run_claude("x", "s", run=_claude_run(0.02), auth="api_key")

            def failed(command, **kwargs):
                envelope = {"type": "result", "subtype": "error_max_budget_usd", "is_error": True,
                            "total_cost_usd": 0.001}
                return subprocess.CompletedProcess(command, 1, stdout=json.dumps(envelope), stderr="")
            with pytest.raises(LlmError):
                run_claude("x", "s", run=failed, auth="api_key")
        return {"shorts": []}

    worker = make_worker(server, handler)
    assert worker.run_once() and worker.run_once()
    assert server.body("/j1/complete")["result"]["llm_cost_usd"] == pytest.approx(0.0333)
    assert server.body("/j2/complete")["result"]["llm_cost_usd"] == 0.0
    assert take_llm_cost() == 0.0


@pytest.mark.parametrize("exc, retryable", [(Retryable("잠깐 장애"), True), (ValueError("버그"), False)])
def test_handler_errors_are_reported_as_fail(exc, retryable):
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        raise exc

    make_worker(server, handler).run_once()
    body = server.body("/j1/fail")
    assert body["retryable"] is retryable and body["worker_id"] == "w-1"
    assert str(exc) in body["error"]
    assert "/j1/complete" not in server.paths()


def test_rejected_input_is_reported_with_reason():
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        raise Rejected("source_too_long", "원본 4000초")

    make_worker(server, handler).run_once()
    assert server.body("/j1/fail") == {"worker_id": "w-1", "error": "원본 4000초", "retryable": False,
                                       "reason": "source_too_long"}


def test_fail_without_reason_sends_no_reason_key():
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        raise ValueError("버그")

    make_worker(server, handler).run_once()
    assert "reason" not in server.body("/j1/fail")


def test_fail_message_is_truncated():
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        raise ValueError("x" * 5000)

    make_worker(server, handler).run_once()
    assert len(server.body("/j1/fail")["error"]) == 2000


def test_rejected_result_becomes_non_retryable_fail():
    reject = httpx.Response(422, json={"error": "InvalidJobResult", "detail": "short_id 중복"})
    server = FakeServer(claims=[JOB], complete=[reject])
    make_worker(server, lambda j, c: {"shorts": []}).run_once()
    body = server.body("/j1/fail")
    assert body["retryable"] is False and "short_id 중복" in body["error"]


def test_complete_is_resent_after_server_error():
    server = FakeServer(claims=[JOB], complete=[httpx.Response(503, json={"error": "StorageUnavailable"})])
    make_worker(server, lambda j, c: {"shorts": []}).run_once()
    assert server.paths().count("/j1/complete") == 2


def test_complete_server_errors_to_the_end_become_retryable_fail():
    down = httpx.Response(503, json={"error": "StorageUnavailable", "detail": "R2"})
    server = FakeServer(claims=[JOB], complete=[down, down, down])
    assert make_worker(server, lambda j, c: {"shorts": []}).run_once() is True
    assert server.paths().count("/j1/complete") == 3
    body = server.body("/j1/fail")
    assert body["retryable"] is True and "503 StorageUnavailable" in body["error"]


def test_complete_connection_errors_to_the_end_become_retryable_fail():
    server = FakeServer(claims=[JOB])

    def transport(req):
        if req.url.path.endswith("/complete"):
            server.calls.append(("/j1/complete", {}))
            raise httpx.ConnectError("연결 끊김")
        return server(req)

    client = JobsClient(BASE, "tok", "w-1", transport=httpx.MockTransport(transport))
    Worker(client, {"plan": lambda j, c: {"shorts": []}}, sleep=lambda s: None).run_once()
    assert server.paths().count("/j1/complete") == 3
    body = server.body("/j1/fail")
    assert body["retryable"] is True and "ConnectError" in body["error"]


def test_complete_client_error_becomes_non_retryable_fail():
    bad = httpx.Response(409, json={"error": "InvalidStateTransition", "detail": "queued"})
    server = FakeServer(claims=[JOB], complete=[bad])
    make_worker(server, lambda j, c: {"shorts": []}).run_once()
    assert server.paths().count("/j1/complete") == 1
    body = server.body("/j1/fail")
    assert body["retryable"] is False and "InvalidStateTransition" in body["error"]


def test_fail_after_complete_failure_is_only_logged():
    down = httpx.Response(503, json={"error": "StorageUnavailable"})
    server = FakeServer(claims=[JOB], complete=[down, down, down])

    def transport(req):
        if req.url.path.endswith("/fail"):
            server.calls.append(("/j1/fail", {}))
            return httpx.Response(500, json={"error": "InternalError"})
        return server(req)

    client = JobsClient(BASE, "tok", "w-1", transport=httpx.MockTransport(transport))
    assert Worker(client, {"plan": lambda j, c: {"shorts": []}}, sleep=lambda s: None).run_once() is True
    assert "/j1/fail" in server.paths()


def test_lease_lost_drops_the_job():
    lost = httpx.Response(409, json={"error": "LeaseLost", "detail": "running"})
    server = FakeServer(claims=[JOB], complete=[lost])
    assert make_worker(server, lambda j, c: {"shorts": []}).run_once() is True
    assert "/j1/fail" not in server.paths()


def test_lease_lost_from_handler_is_not_reported():
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        raise LeaseLost(409, "LeaseLost", "running")

    make_worker(server, handler).run_once()
    assert "/j1/fail" not in server.paths()


def test_heartbeat_extends_lease_and_refreshes_source_url():
    server = FakeServer(claims=[JOB])
    release = threading.Event()
    urls = []

    def handler(job, ctx):
        for _ in range(200):  # heartbeat가 한 번 이상 돌 때까지 기다린다
            if "/j1/heartbeat" in server.paths() and ctx.source_url.endswith("v=2"):
                break
            release.wait(0.01)
        urls.append(ctx.source_url)
        return {"shorts": []}

    make_worker(server, handler, heartbeat_seconds=0.01).run_once()
    assert urls == ["https://r2/src?v=2"]
    assert server.body("/j1/heartbeat") == {"worker_id": "w-1"}


def test_heartbeat_keeps_old_url_when_storage_is_down():
    server = FakeServer(claims=[JOB], heartbeat=lambda: httpx.Response(
        200, json={"job_id": "j1", "lease_expires_at": "x", "source_url": None}))
    urls = []

    def handler(job, ctx):
        for _ in range(200):
            if "/j1/heartbeat" in server.paths():
                break
            threading.Event().wait(0.01)
        urls.append(ctx.source_url)
        return {"shorts": []}

    make_worker(server, handler, heartbeat_seconds=0.01).run_once()
    assert urls == ["https://r2/src?v=1"]


def test_wrong_token_stops_the_worker():
    server = FakeServer(claims=[httpx.Response(401, json={"error": "HTTPError", "detail": "토큰"})])
    with pytest.raises(Unauthorized):
        make_worker(server, lambda j, c: {}).run()


def test_run_backs_off_on_errors_and_stops_on_signal():
    server = FakeServer(claims=[httpx.Response(503, json={"error": "InternalError"}), None, None])
    waits = []
    client = JobsClient(BASE, "tok", "w-1", transport=httpx.MockTransport(server))
    worker = Worker(client, {"plan": lambda j, c: {}}, poll_seconds=7)

    def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            worker.stop()

    worker._sleep = sleep
    worker.run()
    assert waits == [5.0, 7]  # 오류 뒤 5초, 빈 큐 뒤 POLL_SECONDS


def test_only_kinds_with_handlers_are_claimed():
    worker = make_worker(FakeServer(), lambda j, c: {}, kinds=["plan", "render"])
    assert worker.kinds == ["plan"]
    with pytest.raises(ValueError):
        make_worker(FakeServer(), lambda j, c: {}, kinds=["render"])


def test_config_requires_api_base_and_token():
    with pytest.raises(ConfigError):
        from_env({"CUTPICK_API_BASE": "https://x"})
    with pytest.raises(ConfigError):
        from_env({"CUTPICK_API_BASE": "https://x/api", "WORKER_TOKEN": "t"})
    c = from_env({"CUTPICK_API_BASE": "https://x/", "WORKER_TOKEN": "t", "WORKER_KINDS": "plan, render",
                  "WORKER_NAME": "gpu"})
    assert (c.api_base, c.kinds, c.worker_name, c.heartbeat_seconds) == ("https://x", ("plan", "render"), "gpu", 300)


@pytest.mark.parametrize("message", [
    "CUDA out of memory. Tried to allocate 2.00 GiB",
    "CUDA failed with error out of memory",
    "[ONNXRuntimeError] : 6 : RUNTIME_EXCEPTION : CUDA failure 2: out of memory",
    "Failed to allocate memory for requested buffer of size 123456",
    "CUDA_ERROR_OUT_OF_MEMORY",
])
def test_cuda_out_of_memory_is_retryable(message):
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        raise RuntimeError(message)

    make_worker(server, handler).run_once()
    assert server.body("/j1/fail")["retryable"] is True


def test_wrapped_cuda_out_of_memory_is_retryable():
    server = FakeServer(claims=[JOB])

    def handler(job, ctx):
        try:
            raise RuntimeError("CUDA out of memory")
        except RuntimeError as e:
            raise ValueError("받아쓰기 실패") from e

    make_worker(server, handler).run_once()
    assert server.body("/j1/fail")["retryable"] is True


def test_deadline_exceeded_sends_fail_and_exits():
    server = FakeServer(claims=[JOB])
    exited = threading.Event()
    codes = []

    def handler(job, ctx):
        assert exited.wait(5)  # 진짜 처리기처럼 기한을 넘겨 계속 돈다
        return {"shorts": []}

    def fake_exit(code):
        codes.append(code)
        exited.set()

    make_worker(server, handler, deadlines={"plan": 0.05}, exit=fake_exit).run_once()
    assert codes and codes[0] != 0
    body = server.body("/j1/fail")
    assert body["retryable"] is True and body["error"] == f"작업 시간 초과(plan {0.05 / 60:g}분)"
    assert "/j1/complete" not in server.paths()


def test_rejected_after_deadline_is_not_reported_again():
    server = FakeServer(claims=[JOB])
    exited = threading.Event()

    def handler(job, ctx):
        assert exited.wait(5)  # 기한을 넘겨 시간 초과 fail이 먼저 나간다
        raise Rejected("source_too_long", "원본 4000초")

    make_worker(server, handler, deadlines={"plan": 0.05}, exit=lambda code: exited.set()).run_once()
    fails = [b for p, b in server.calls if p.endswith("/fail")]
    assert len(fails) == 1 and "reason" not in fails[0] and fails[0]["retryable"] is True


def test_deadline_message_uses_minutes():
    server = FakeServer(claims=[JOB])
    now = [0.0]
    exited = threading.Event()

    def handler(job, ctx):
        now[0] = 31 * 60  # 시계를 plan 기한(30분) 뒤로 옮긴다
        assert exited.wait(5)
        return {}

    make_worker(server, handler, heartbeat_seconds=0.01, clock=lambda: now[0],
                exit=lambda code: exited.set()).run_once()
    assert server.body("/j1/fail")["error"] == "작업 시간 초과(plan 30분)"


def test_within_deadline_completes_without_exit():
    server = FakeServer(claims=[JOB])
    codes = []
    make_worker(server, lambda j, c: {"shorts": []}, deadlines={"plan": 60}, exit=codes.append).run_once()
    assert codes == []
    assert "/j1/complete" in server.paths() and "/j1/fail" not in server.paths()


def test_handler_runs_inside_gpu_lock():
    server = FakeServer(claims=[JOB])
    events = []

    class Lock:
        def __enter__(self):
            events.append("잡음")

        def __exit__(self, *a):
            events.append("놓음")

    make_worker(server, lambda j, c: events.append("처리") or {"shorts": []}, lock=Lock).run_once()
    assert events == ["잡음", "처리", "놓음"]


@pytest.mark.skipif(not Path("/proc").is_dir(), reason="/proc가 있는 리눅스에서만")
def test_kill_descendants_kills_children_and_grandchildren():
    # 별도 프로세스에서 sleep 자식·손자를 띄우고 정리 함수를 부른다(pytest 자신의 자식은 건드리지 않는다)
    code = ("import subprocess\n"
            "from runner.loop import _kill_descendants\n"
            "a = subprocess.Popen(['sleep', '30'])\n"
            "b = subprocess.Popen(['sh', '-c', 'sleep 30 & echo $!; wait'], stdout=subprocess.PIPE, text=True)\n"
            "grandchild = b.stdout.readline().strip()\n"
            "_kill_descendants()\n"
            "print(a.wait(5), b.wait(5), grandchild)\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                         capture_output=True, text=True, timeout=20)
    child, shell, grandchild = out.stdout.split()
    assert (child, shell) == ("-9", "-9"), out.stderr
    for _ in range(50):  # 고아가 된 손자는 init이 거둔다. 남아 있어도 좀비(Z)여야 한다
        stat = Path(f"/proc/{grandchild}/stat")
        if not stat.exists() or stat.read_text().rsplit(")", 1)[1].split()[0] == "Z":
            break
        threading.Event().wait(0.02)
    else:
        raise AssertionError("손자 sleep이 살아 있다")


def test_require_gpu_is_off_by_default():
    require_gpu(lambda: 0, {})
    require_gpu(lambda: 0, {"CUTPICK_REQUIRE_GPU": "0"})


def test_require_gpu_passes_with_a_cuda_device():
    require_gpu(lambda: 1, {"CUTPICK_REQUIRE_GPU": "1"})


def test_require_gpu_fails_without_cuda_device():
    with pytest.raises(ConfigError, match="CUDA 장치가 없다"):
        require_gpu(lambda: 0, {"CUTPICK_REQUIRE_GPU": "1"})


def test_require_gpu_fails_when_cuda_cannot_be_read():
    def broken() -> int:
        raise ImportError("No module named 'ctranslate2'")

    with pytest.raises(ConfigError, match="확인하지 못했다"):
        require_gpu(broken, {"CUTPICK_REQUIRE_GPU": "1"})


def test_loop_context_is_remote_and_refuses_file_urls(tmp_path):
    from runner.io import download_source
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    server = FakeServer(claims=[{**JOB, "source_url": secret.as_uri()}])
    seen = {}

    def handler(job, ctx):
        seen["remote"] = ctx.remote
        download_source(ctx, tmp_path / "out")
        return {}

    make_worker(server, handler).run_once()
    body = server.body("/j1/fail")
    assert seen == {"remote": True}
    assert body["retryable"] is False and "UnsafeUrl" in body["error"]
    assert not (tmp_path / "out").exists()


def test_fail_report_drops_signed_query():
    server = FakeServer(claims=[JOB])
    signed = "https://acct.r2.cloudflarestorage.com/b/k?X-Amz-Credential=AKIAX&X-Amz-Signature=deadbeef"

    def handler(job, ctx):
        raise RuntimeError(f"Client error '403 Forbidden' for url '{signed}'")

    make_worker(server, handler).run_once()
    error = server.body("/j1/fail")["error"]
    assert "deadbeef" not in error and "X-Amz" not in error and "AKIAX" not in error
    assert "https://acct.r2.cloudflarestorage.com/b/k" in error


@pytest.mark.parametrize("base", ["http://api.cutpick.co.kr", "http://192.168.0.10:8000", "ftp://x"])
def test_config_refuses_plain_http_except_localhost(base):
    with pytest.raises(ConfigError, match="https"):
        from_env({"CUTPICK_API_BASE": base, "WORKER_TOKEN": "t"})


@pytest.mark.parametrize("base", ["http://localhost:8001", "http://127.0.0.1:8001", "https://api.cutpick.co.kr"])
def test_config_allows_https_and_local_http(base):
    assert from_env({"CUTPICK_API_BASE": base, "WORKER_TOKEN": "t"}).api_base == base
