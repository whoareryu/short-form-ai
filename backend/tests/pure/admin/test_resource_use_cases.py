"""리소스·할당량 유스케이스 테스트. 대역은 output port만(서버·저장소·그래프·DB·시계)."""

import threading
import time
from datetime import UTC, date, datetime, timedelta

import pytest

from apps.admin.app.dtos.admin_dtos import LlmCostRow
from apps.admin.app.dtos.resource_dtos import (
    ByteUsage,
    DiskUsage,
    GraphUsage,
    IpCount,
    PrefixUsage,
    ResourceSettings,
    ServerResources,
    StorageUsage,
    UsageMetrics,
    WorkerActivity,
)
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.graph_usage_reader import GraphUsageReader
from apps.admin.app.ports.output.job_queue_reader import JobQueueReader
from apps.admin.app.ports.output.llm_cost_reader import LlmCostReader
from apps.admin.app.ports.output.server_probe import ServerProbe
from apps.admin.app.ports.output.storage_usage_reader import StorageUsageReader
from apps.admin.app.ports.output.top_ip_reader import TopIpReader
from apps.admin.app.use_cases.resource_use_cases import GetResourcesService
from apps.admin.domain.errors import ResourceUnavailable
from apps.admin.domain.value_objects.resource_limits import R2_FREE_STORAGE_BYTES

NOW = datetime(2026, 12, 24, 3, 0, tzinfo=UTC)  # 한국 12:00
TODAY = date(2026, 12, 24)
SECRET = "sk-very-secret-token"


class FixedClock(Clock):
    def now(self) -> datetime:
        return NOW


class FakeServer(ServerProbe):
    def snapshot(self) -> ServerResources:
        return ServerResources(
            scope="container", scope_note="컨테이너", cpu_percent=12.5, cpu_cores=8, load_avg_1m=0.5,
            memory=ByteUsage(used_bytes=4, total_bytes=16, percent=25.0),
            disks=[DiskUsage(label="root", path="/", usage=ByteUsage(used_bytes=1, total_bytes=2, percent=50.0))],
            boot_time=NOW - timedelta(hours=2), uptime_seconds=7200,
        )


class FakeStorage(StorageUsageReader):
    def __init__(self, delay: float = 0) -> None:
        self.delay = delay

    def usage(self) -> StorageUsage:
        time.sleep(self.delay)
        return StorageUsage(objects=3, bytes=R2_FREE_STORAGE_BYTES // 4, truncated=False, measured_at=NOW,
                            top_prefixes=[PrefixUsage(prefix="projects/", objects=3, bytes=R2_FREE_STORAGE_BYTES // 4)])


class FakeGraph(GraphUsageReader):
    def usage(self) -> GraphUsage:
        return GraphUsage(app=UsageMetrics(call_count=3, total_cputime=1, total_time=2),
                          business=[UsageMetrics(type="instagram", call_count=10, total_cputime=0, total_time=5)],
                          measured_at=NOW)


class FakeJobs(JobQueueReader):
    def status_counts(self) -> dict[str, int]:
        return {"queued": 2, "running": 1, "succeeded": 7}

    def oldest_queued_created_at(self) -> datetime | None:
        return NOW - timedelta(minutes=5)

    def worker_activity(self) -> WorkerActivity:
        return WorkerActivity(last_claimed_at=NOW - timedelta(minutes=3), last_heartbeat_at=NOW - timedelta(minutes=1),
                              last_finished_at=NOW - timedelta(hours=1), running_jobs=1, live_leases=1,
                              worker_ids=["gpu-pc"])


class FakeIps(TopIpReader):
    def __init__(self) -> None:
        self.calls: list[tuple[datetime, int]] = []

    def top_ips(self, since: datetime, limit: int) -> list[IpCount]:
        self.calls.append((since, limit))
        return [IpCount(ip_hash="a" * 32, ip_prefix="203.0.113.0/24", requests=42)]


class FakeCosts(LlmCostReader):
    def __init__(self) -> None:
        self.since: datetime | None = None

    def daily_by_kind(self, since: datetime) -> list[LlmCostRow]:
        self.since = since
        return [
            LlmCostRow(day=date(2026, 12, 1), kind="plan", cost_usd=1.5, jobs=3, unreported_jobs=1),
            LlmCostRow(day=TODAY, kind="plan", cost_usd=0.25, jobs=1, unreported_jobs=0),
            LlmCostRow(day=TODAY, kind="compose", cost_usd=0.25, jobs=2, unreported_jobs=0),
        ]


class Broken(ServerProbe, StorageUsageReader, GraphUsageReader):
    """알려진 오류는 그 글을, 모르는 오류는 종류 이름만 보인다."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def snapshot(self) -> ServerResources:
        raise self.error

    def usage(self):  # 저장소·그래프 둘 다
        raise self.error


def service(**overrides) -> GetResourcesService:
    parts = dict(server=FakeServer(), storage=FakeStorage(), graph=FakeGraph(), jobs=FakeJobs(), ips=FakeIps(),
                 costs=FakeCosts(), clock=FixedClock(),
                 settings=ResourceSettings(llm_monthly_budget_usd=10.0, ig_token_issued="2026-11-01",
                                           worker_alive_seconds=600))
    parts.update(overrides)
    return GetResourcesService(**parts)


def test_all_sections_ok():
    report = service().execute()
    assert report.generated_at == NOW
    assert report.server.error is None and report.server.data.scope == "container"
    storage = report.storage.data
    assert storage.objects == 3 and storage.free_limit_bytes == R2_FREE_STORAGE_BYTES
    assert storage.free_limit_percent == 25.0
    assert report.queue.data.counts == {"queued": 2, "running": 1, "succeeded": 7, "failed": 0}
    assert report.queue.data.oldest_wait_seconds == 300
    assert report.fixed_limits and all(f.source.startswith("https://") for f in report.fixed_limits)


def test_worker_busy_and_gpu_unknown():
    worker = service().execute().worker.data
    assert worker.state == "busy" and worker.last_seen_at == NOW - timedelta(minutes=1)
    assert worker.gpu is None and worker.gpu_reason


def test_worker_state_recent_and_unknown():
    class Idle(FakeJobs):
        def __init__(self, ago: timedelta | None) -> None:
            self.ago = ago

        def worker_activity(self) -> WorkerActivity:
            at = NOW - self.ago if self.ago else None
            return WorkerActivity(last_claimed_at=at, last_heartbeat_at=None, last_finished_at=None, running_jobs=0,
                                  live_leases=0, worker_ids=[])

    assert service(jobs=Idle(timedelta(minutes=5))).execute().worker.data.state == "recent"
    assert service(jobs=Idle(timedelta(hours=2))).execute().worker.data.state == "unknown"
    never = service(jobs=Idle(None)).execute().worker.data
    assert never.state == "unknown" and never.last_seen_at is None


def test_llm_month_and_today_with_budget():
    costs = FakeCosts()
    llm = service(costs=costs).execute().llm.data
    assert costs.since == datetime(2026, 12, 1, tzinfo=UTC) - timedelta(hours=9)  # 한국 1일 자정
    assert (llm.month_usd, llm.today_usd, llm.month_jobs, llm.month_unreported_jobs) == (2.0, 0.5, 6, 1)
    assert llm.monthly_limit_usd == 10.0 and llm.month_percent == 20.0


def test_llm_without_budget_is_null():
    s = ResourceSettings(llm_monthly_budget_usd=None, ig_token_issued="", worker_alive_seconds=600)
    llm = service(settings=s).execute().llm.data
    assert llm.monthly_limit_usd is None and llm.month_percent is None


def test_instagram_usage_and_token_age():
    ig = service().execute().instagram.data
    assert ig.usage.business[0].call_count == 10 and ig.usage_error is None
    assert (ig.token_issued, ig.token_age_days, ig.token_days_left) == (date(2026, 11, 1), 53, 37)


def test_instagram_token_rejected_keeps_token_age_and_hides_secret():
    report = service(graph=Broken(ResourceUnavailable("그래프 응답 401 (190)"))).execute()
    ig = report.instagram
    assert ig.error is None and ig.data.usage is None and ig.data.usage_error == "그래프 응답 401 (190)"
    assert ig.data.token_age_days == 53
    unknown = service(graph=Broken(RuntimeError(f"boom {SECRET}"))).execute().instagram.data
    assert SECRET not in unknown.usage_error and "RuntimeError" in unknown.usage_error


def test_instagram_issued_unset_or_invalid():
    for issued in ("", "2026/11/01"):
        s = ResourceSettings(llm_monthly_budget_usd=None, ig_token_issued=issued, worker_alive_seconds=600)
        ig = service(settings=s).execute().instagram.data
        assert ig.token_issued is None and ig.token_days_left is None and ig.token_note


def test_ip_traffic_top_and_rules():
    ips = FakeIps()
    traffic = service(ips=ips).execute().ip_traffic.data
    assert [c[0] for c in ips.calls] == [NOW - timedelta(hours=1), NOW - timedelta(hours=24)]
    assert traffic.top_1h[0].requests == 42 and traffic.top_24h[0].ip_hash == "a" * 32
    assert {r.id for r in traffic.rules} >= {"R2", "R6"}
    assert traffic.request_limit.requests == 300 and traffic.request_limit.window_seconds == 300
    assert "Cloudflare" in traffic.cloudflare_rate_limit


def test_each_section_fails_alone():
    report = service(server=Broken(RuntimeError(SECRET)), storage=Broken(ResourceUnavailable("R2 설정 없음"))).execute()
    assert report.server.data is None and report.server.error == "측정 실패(RuntimeError)"
    assert report.storage.data is None and report.storage.error == "R2 설정 없음"
    assert report.queue.error is None and report.llm.error is None and report.ip_traffic.error is None


def test_db_section_failure_is_contained():
    class BrokenJobs(FakeJobs):
        def status_counts(self) -> dict[str, int]:
            raise RuntimeError("db down")

        def worker_activity(self) -> WorkerActivity:
            raise RuntimeError("db down")

    report = service(jobs=BrokenJobs()).execute()
    assert report.queue.error and report.worker.error and report.server.error is None


def test_slow_external_section_does_not_block_response():
    release = threading.Event()

    class Slow(StorageUsageReader):
        def usage(self) -> StorageUsage:
            release.wait(5)
            raise ResourceUnavailable("늦음")

    started = time.monotonic()
    report = service(storage=Slow(), deadline_seconds=0.2).execute()
    elapsed = time.monotonic() - started
    release.set()
    assert elapsed < 1.0
    assert report.storage.data is None and "측정 중" in report.storage.error
    assert report.server.error is None


@pytest.mark.parametrize("issued, left", [("2026-12-24", 90), ("2026-09-01", 0)])
def test_token_days_left_bounds(issued, left):
    s = ResourceSettings(llm_monthly_budget_usd=None, ig_token_issued=issued, worker_alive_seconds=600)
    assert service(settings=s).execute().instagram.data.token_days_left == left


def test_failed_section_logs_name_and_type_only(caplog):
    service(server=Broken(RuntimeError(SECRET)), graph=Broken(ResourceUnavailable(f"거절 {SECRET}"))).execute()
    assert "server" in caplog.text and "RuntimeError" in caplog.text
    assert "instagram" in caplog.text and "ResourceUnavailable" in caplog.text
    assert SECRET not in caplog.text
