"""폴링 루프 테스트. httpx.MockTransport로 가짜 백엔드를 둔다. 실제 서버는 부르지 않는다."""

import json
import threading

import httpx
import pytest

from runner.client import JobsClient, LeaseLost
from runner.config import ConfigError, from_env
from runner.jobs import Retryable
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
    assert server.body("/j1/complete") == {"worker_id": "w-1", "result": {"shorts": []}}
    assert "/j1/fail" not in server.paths()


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
