"""리소스·할당량 API와 어댑터. DB는 실제 마이그레이션 뒤 스키마, 외부(R2·그래프)는 가짜 클라이언트로."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from botocore.exceptions import ClientError

from apps.admin.adapter.outbound.cache.ttl_cache import TtlCache
from apps.admin.adapter.outbound.graph.graph_usage_reader import GraphApiUsageReader
from apps.admin.adapter.outbound.readers.sql_access_log_reader import SqlAccessLogReader
from apps.admin.adapter.outbound.readers.sql_job_queue_reader import SqlJobQueueReader
from apps.admin.adapter.outbound.storage.r2_storage_usage_reader import R2StorageUsageReader
from apps.admin.adapter.outbound.system.psutil_server_probe import PsutilServerProbe
from apps.admin.app.dtos.resource_dtos import GraphUsage, StorageUsage
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.graph_usage_reader import GraphUsageReader
from apps.admin.app.ports.output.storage_usage_reader import StorageUsageReader
from apps.admin.dependencies import admin_dependencies as deps
from apps.admin.domain.errors import ResourceUnavailable
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from core.matrix.grid_operator_access_log_manager import AccessLogOrm
from main import app
from tests.integration.admin.test_admin_access import ADMIN, admins, auth, client, users  # noqa: F401  fixture

NOW = datetime.now(UTC)
TOKEN = "EAAG-secret-token"


class FixedClock(Clock):
    def now(self) -> datetime:
        return NOW


# --- 어댑터 ---


def test_ttl_cache_keeps_value_until_ttl_and_does_not_keep_errors():
    t = [0.0]
    cache = TtlCache(ttl_seconds=300, now=lambda: t[0])
    calls = []
    assert cache.get(lambda: calls.append(1) or "a") == "a"
    t[0] = 299
    assert cache.get(lambda: calls.append(1) or "b") == "a" and len(calls) == 1
    t[0] = 301
    with pytest.raises(RuntimeError):
        cache.get(lambda: (_ for _ in ()).throw(RuntimeError("x")))
    assert cache.get(lambda: "c") == "c"


class FakeS3:
    def __init__(self, pages: list[list[tuple[str, int]]], error: Exception | None = None) -> None:
        self.pages = pages
        self.error = error
        self.calls = 0

    def list_objects_v2(self, **kwargs):
        if self.error:
            raise self.error
        i = int(kwargs.get("ContinuationToken", "0"))
        self.calls += 1
        page = {"Contents": [{"Key": k, "Size": s} for k, s in self.pages[i]],
                "IsTruncated": i + 1 < len(self.pages)}
        if page["IsTruncated"]:
            page["NextContinuationToken"] = str(i + 1)
        return page


def r2(client, max_pages: int = 10) -> R2StorageUsageReader:
    return R2StorageUsageReader(lambda: client, "bucket", FixedClock(), TtlCache(300), max_pages=max_pages)


def test_r2_usage_sums_pages_and_prefixes():
    s3 = FakeS3([[("projects/a/src.mp4", 100), ("projects/b/out.mp4", 50)], [("backups/db.gz", 30), ("root.txt", 1)]])
    usage = r2(s3).usage()
    assert (usage.objects, usage.bytes, usage.truncated, usage.measured_at) == (4, 181, False, NOW)
    assert [(p.prefix, p.objects, p.bytes) for p in usage.top_prefixes] == [
        ("projects/", 2, 150), ("backups/", 1, 30), ("(루트)", 1, 1)]


def test_r2_usage_is_cached_and_truncated_by_page_cap():
    s3 = FakeS3([[("a/1", 1)], [("a/2", 1)], [("a/3", 1)]])
    reader = r2(s3, max_pages=2)
    usage = reader.usage()
    assert usage.objects == 2 and usage.truncated
    reader.usage()
    assert s3.calls == 2  # 두 번째는 캐시


def test_r2_unconfigured_or_rejected():
    with pytest.raises(ResourceUnavailable, match="R2 설정"):
        R2StorageUsageReader(None, "", FixedClock(), TtlCache(300)).usage()
    denied = ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "ListObjectsV2")
    with pytest.raises(ResourceUnavailable, match="AccessDenied"):
        r2(FakeS3([], error=denied)).usage()


def graph(handle, token: str = TOKEN) -> GraphApiUsageReader:
    return GraphApiUsageReader(token, httpx.Client(transport=httpx.MockTransport(handle)), FixedClock(), TtlCache(60))


def test_graph_usage_reads_headers_with_bearer_token_outside_url():
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "1"}, headers={
            "X-App-Usage": json.dumps({"call_count": 4, "total_cputime": 1, "total_time": 2}),
            "X-Business-Use-Case-Usage": json.dumps({"1784": [{"type": "instagram", "call_count": 12,
                                                               "total_cputime": 3, "total_time": 5,
                                                               "estimated_time_to_regain_access": 0}]}),
        })

    usage = graph(handle).usage()
    assert usage.app.call_count == 4 and usage.business[0].type == "instagram" and usage.business[0].call_count == 12
    assert usage.measured_at == NOW
    assert seen[0].headers["authorization"] == f"Bearer {TOKEN}" and TOKEN not in str(seen[0].url)


def test_graph_usage_without_headers_is_empty():
    usage = graph(lambda r: httpx.Response(200, json={"id": "1"})).usage()
    assert usage.app is None and usage.business == []


def test_graph_errors_never_contain_token():
    def rejected(request):
        return httpx.Response(400, json={"error": {"message": f"Invalid OAuth access token {TOKEN}", "code": 190}})

    def broken(request):
        raise httpx.ConnectTimeout(f"timeout {TOKEN}")

    for handle, expected in ((rejected, "그래프 응답 400 (코드 190)"), (broken, "그래프 연결 실패(ConnectTimeout)")):
        with pytest.raises(ResourceUnavailable) as e:
            graph(handle).usage()
        assert str(e.value) == expected and TOKEN not in str(e.value)
    with pytest.raises(ResourceUnavailable, match="토큰"):
        graph(rejected, token="").usage()


def test_psutil_probe_reads_this_machine(tmp_path):
    probe = PsutilServerProbe(disks=(("root", "/"), ("missing", str(tmp_path / "none"))),
                              in_container=lambda: True, cpu_interval=0.01)
    s = probe.snapshot()
    assert s.scope == "container" and "컨테이너" in s.scope_note
    assert s.cpu_cores >= 1 and 0 <= s.cpu_percent <= 100
    assert s.memory.total_bytes > 0 and [d.label for d in s.disks] == ["root"]
    assert s.uptime_seconds > 0
    assert PsutilServerProbe(in_container=lambda: False, cpu_interval=0.01).snapshot().scope == "host"


def add_job(db_session, status: str, created: datetime, **extra) -> None:
    fields = dict(id=uuid4(), project_id=uuid4(), kind="plan", status=status, payload={}, attempts=1, max_attempts=3,
                  worker_id=None, lease_expires_at=None, last_error=None, available_at=created, created_at=created,
                  updated_at=created, claimed_at=None, llm_cost_usd=None)
    db_session.add(JobOrm(**{**fields, **extra}))


@pytest.fixture
def jobs(db_session):
    db_session.query(JobOrm).delete()  # 테스트 트랜잭션 안에서만 지운다(끝나면 되돌린다)
    add_job(db_session, "queued", NOW - timedelta(minutes=30))
    add_job(db_session, "queued", NOW - timedelta(minutes=5))
    add_job(db_session, "running", NOW - timedelta(minutes=10), worker_id="gpu-pc", claimed_at=NOW - timedelta(minutes=9),
            updated_at=NOW - timedelta(minutes=1), lease_expires_at=NOW + timedelta(minutes=20))
    add_job(db_session, "succeeded", NOW - timedelta(hours=1), worker_id="gpu-pc",
            claimed_at=NOW - timedelta(minutes=50), updated_at=NOW - timedelta(minutes=40))
    db_session.flush()


def test_sql_job_queue_reader(db_session, jobs):
    reader = SqlJobQueueReader(db_session)
    assert reader.status_counts() == {"queued": 2, "running": 1, "succeeded": 1}
    assert reader.oldest_queued_created_at() == NOW - timedelta(minutes=30)
    a = reader.worker_activity()
    assert (a.last_claimed_at, a.last_heartbeat_at, a.last_finished_at) == (
        NOW - timedelta(minutes=9), NOW - timedelta(minutes=1), NOW - timedelta(minutes=40))
    assert (a.running_jobs, a.live_leases, a.worker_ids) == (1, 1, ["gpu-pc"])


def add_log(db_session, at: datetime, ip_hash: str | None, ip_prefix: str | None) -> None:
    db_session.add(AccessLogOrm(id=uuid4(), at=at, method="GET", path="/x", route="/x", status=200, duration_ms=1,
                                ip_hash=ip_hash, ip_prefix=ip_prefix, source="api"))


def test_top_ips_by_hash_then_prefix(db_session):
    db_session.query(AccessLogOrm).delete()  # 다른 테스트가 남긴 줄. 이 트랜잭션 안에서만 지운다
    since = NOW - timedelta(minutes=1)
    for _ in range(3):
        add_log(db_session, NOW, "a" * 32, "203.0.113.0/24")
    add_log(db_session, NOW, None, "198.51.100.0/24")
    add_log(db_session, NOW, None, None)  # 키 없는 줄은 뺀다
    add_log(db_session, NOW - timedelta(hours=2), "b" * 32, None)  # 기간 밖
    db_session.flush()
    top = SqlAccessLogReader(db_session).top_ips(since, 10)
    assert [(c.ip_hash, c.ip_prefix, c.requests) for c in top] == [
        ("a" * 32, "203.0.113.0/24", 3), (None, "198.51.100.0/24", 1)]


# --- API ---


class StubStorage(StorageUsageReader):
    def usage(self) -> StorageUsage:
        return StorageUsage(objects=1, bytes=10, top_prefixes=[], truncated=False, measured_at=NOW)


class RejectedGraph(GraphUsageReader):
    def usage(self) -> GraphUsage:
        raise ResourceUnavailable("그래프 응답 401 (코드 190)")


@pytest.fixture
def external():
    app.dependency_overrides[deps.get_storage_usage_reader] = StubStorage
    app.dependency_overrides[deps.get_graph_usage_reader] = RejectedGraph
    app.dependency_overrides[deps.get_server_probe] = lambda: PsutilServerProbe(cpu_interval=0.01)
    yield
    for key in (deps.get_storage_usage_reader, deps.get_graph_usage_reader, deps.get_server_probe):
        app.dependency_overrides.pop(key, None)


def test_resources_api(client, auth, admins, jobs, external):
    res = client.get(f"{ADMIN}/resources", headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["server"]["error"] is None and body["server"]["data"]["cpu_cores"] >= 1
    assert body["queue"]["data"]["counts"] == {"queued": 2, "running": 1, "succeeded": 1, "failed": 0}
    assert body["worker"]["data"]["state"] == "busy" and body["worker"]["data"]["gpu"] is None
    assert body["storage"]["data"]["objects"] == 1
    assert body["instagram"]["error"] is None and body["instagram"]["data"]["usage"] is None
    assert body["instagram"]["data"]["usage_error"] == "그래프 응답 401 (코드 190)"
    assert body["llm"]["data"]["month_usd"] >= 0 and body["ip_traffic"]["error"] is None
    assert body["fixed_limits"]


def test_resources_api_requires_admin(client, auth, admins):
    assert client.get(f"{ADMIN}/resources").status_code == 401
    res = client.get(f"{ADMIN}/resources", headers=auth("member"))
    assert (res.status_code, res.json()["error"]) == (403, "admin_only")
