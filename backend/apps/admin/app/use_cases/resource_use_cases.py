"""리소스·할당량 유스케이스. 열 때마다 읽고, 항목마다 따로 실패한다.

외부 호출(서버 CPU 측정, R2 목록, 그래프 API)은 스레드에서 함께 돌리고 deadline_seconds까지만 기다린다.
늦은 항목은 "측정 중"으로 내보내고, 스레드는 계속 돌아 어댑터의 캐시를 채운다(다음에 열면 나온다).
DB 항목은 요청 세션이 스레드 안전하지 않아 요청 스레드에서 읽는다.
"""

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import date, datetime, time as day_time, timedelta
from typing import TypeVar

from apps.admin.app.dtos.resource_dtos import (
    FixedLimit,
    GraphUsage,
    InstagramQuota,
    IpTraffic,
    JobQueue,
    LlmUsage,
    RequestLimit,
    ResourceSettings,
    ResourcesReport,
    Section,
    StorageReport,
    WorkerStatus,
)
from apps.admin.app.dtos.visit_dtos import RuleInfo
from apps.admin.app.ports.input.resource_use_cases import GetResources
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.graph_usage_reader import GraphUsageReader
from apps.admin.app.ports.output.job_queue_reader import JobQueueReader
from apps.admin.app.ports.output.llm_cost_reader import LlmCostReader
from apps.admin.app.ports.output.server_probe import ServerProbe
from apps.admin.app.ports.output.storage_usage_reader import StorageUsageReader
from apps.admin.app.ports.output.top_ip_reader import TopIpReader
from apps.admin.domain.errors import ResourceUnavailable
from apps.admin.domain.value_objects import resource_limits as limits
from apps.admin.domain.value_objects.report_range import SERVICE_TZ
from apps.admin.domain.value_objects.security_rules import R2_REQUESTS, R2_WINDOW, RULES

T = TypeVar("T")

DEADLINE_SECONDS = 1.5  # 외부 항목을 기다리는 최대 시간(응답 전체 1~2초 목표)
TOP_IPS = 10
JOB_STATUSES = ("queued", "running", "succeeded", "failed")
GPU_REASON = "작업자 계약에 GPU 지표가 없다(작업자는 claim·heartbeat·complete만 보내고 빈 폴링은 기록되지 않는다)"
SLOW_ERROR = "측정 중: 시간이 걸려 이번 응답에서 뺐다. 잠시 뒤 다시 열면 나온다"

FIXED_LIMITS = (
    FixedLimit(service="Cloudflare R2", item="저장 용량(무료, 월)", limit=limits.R2_FREE_STORAGE_BYTES, unit="bytes",
               source=limits.R2_PRICING_URL),
    FixedLimit(service="Cloudflare R2", item="Class A 작업(쓰기·목록, 무료, 월)", limit=limits.R2_FREE_CLASS_A_OPS,
               unit="requests", source=limits.R2_PRICING_URL),
    FixedLimit(service="Cloudflare R2", item="Class B 작업(읽기, 무료, 월)", limit=limits.R2_FREE_CLASS_B_OPS,
               unit="requests", source=limits.R2_PRICING_URL),
)


def _error(e: Exception) -> str:
    """알려진 오류는 그 글을, 모르는 오류는 종류 이름만(메시지에 비밀이 섞일 수 있다)."""
    return str(e) if isinstance(e, ResourceUnavailable) else f"측정 실패({type(e).__name__})"


def _run(read: Callable[[], T]) -> Section[T]:
    try:
        return Section(data=read())
    except Exception as e:  # noqa: BLE001  항목 하나가 응답 전체를 깨지 않게
        return Section(error=_error(e))


def _wait(future: Future, deadline: float) -> Section:
    try:
        return Section(data=future.result(timeout=max(0.0, deadline - time.monotonic())))
    except FutureTimeout:
        return Section(error=SLOW_ERROR)
    except Exception as e:  # noqa: BLE001
        return Section(error=_error(e))


def _percent(part: float, whole: float) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


class GetResourcesService(GetResources):
    def __init__(self, server: ServerProbe, storage: StorageUsageReader, graph: GraphUsageReader,
                 jobs: JobQueueReader, ips: TopIpReader, costs: LlmCostReader, clock: Clock,
                 settings: ResourceSettings, deadline_seconds: float = DEADLINE_SECONDS) -> None:
        self._server = server
        self._storage = storage
        self._graph = graph
        self._jobs = jobs
        self._ips = ips
        self._costs = costs
        self._clock = clock
        self._settings = settings
        self._deadline_seconds = deadline_seconds

    def execute(self) -> ResourcesReport:
        now = self._clock.now()
        deadline = time.monotonic() + self._deadline_seconds
        pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="admin-resources")
        try:
            server_f = pool.submit(self._server.snapshot)
            storage_f = pool.submit(self._storage.usage)
            graph_f = pool.submit(self._graph.usage)
            worker = _run(lambda: self._worker(now))
            queue = _run(lambda: self._queue(now))
            llm = _run(lambda: self._llm(now))
            ip_traffic = _run(lambda: self._ip_traffic(now))
            server = _wait(server_f, deadline)
            storage_raw = _wait(storage_f, deadline)
            graph = _wait(graph_f, deadline)
        finally:
            pool.shutdown(wait=False)  # 늦은 스레드는 끝까지 돌아 캐시를 채운다
        storage = Section[StorageReport](error=storage_raw.error)
        if storage_raw.data is not None:
            u = storage_raw.data
            storage = Section(data=StorageReport(
                **u.model_dump(), free_limit_bytes=limits.R2_FREE_STORAGE_BYTES,
                free_limit_percent=_percent(u.bytes, limits.R2_FREE_STORAGE_BYTES)))
        return ResourcesReport(
            generated_at=now, server=server, worker=worker, queue=queue, storage=storage, llm=llm,
            instagram=_run(lambda: self._instagram(now, graph)), ip_traffic=ip_traffic,
            fixed_limits=list(FIXED_LIMITS),
        )

    def _worker(self, now: datetime) -> WorkerStatus:
        a = self._jobs.worker_activity()
        seen = [t for t in (a.last_claimed_at, a.last_heartbeat_at, a.last_finished_at) if t]
        last = max(seen) if seen else None
        alive = self._settings.worker_alive_seconds
        if a.live_leases:
            state = "busy"
        elif last and now - last <= timedelta(seconds=alive):
            state = "recent"
        else:
            state = "unknown"
        return WorkerStatus(state=state, last_seen_at=last, activity=a, alive_window_seconds=alive,
                            gpu_reason=GPU_REASON)

    def _queue(self, now: datetime) -> JobQueue:
        counts = self._jobs.status_counts()
        oldest = self._jobs.oldest_queued_created_at()
        return JobQueue(
            counts={**{s: 0 for s in JOB_STATUSES}, **counts}, oldest_queued_at=oldest,
            oldest_wait_seconds=max(0, int((now - oldest).total_seconds())) if oldest else None,
        )

    def _llm(self, now: datetime) -> LlmUsage:
        today = now.astimezone(SERVICE_TZ).date()
        since = datetime.combine(today.replace(day=1), day_time(), SERVICE_TZ)
        rows = self._costs.daily_by_kind(since)
        month = round(sum(r.cost_usd for r in rows), 4)
        budget = self._settings.llm_monthly_budget_usd
        return LlmUsage(
            month_since=since, month_usd=month,
            today_usd=round(sum(r.cost_usd for r in rows if r.day == today), 4),
            month_jobs=sum(r.jobs for r in rows), month_unreported_jobs=sum(r.unreported_jobs for r in rows),
            monthly_limit_usd=budget, month_percent=_percent(month, budget) if budget else None,
        )

    def _instagram(self, now: datetime, graph: Section[GraphUsage]) -> InstagramQuota:
        issued: date | None = None
        note: str | None = None
        raw = self._settings.ig_token_issued.strip()
        if not raw:
            note = "토큰 발급일 설정(IG_TOKEN_ISSUED)이 없다"
        else:
            try:
                issued = date.fromisoformat(raw)
            except ValueError:
                note = "토큰 발급일 설정(IG_TOKEN_ISSUED)이 YYYY-MM-DD가 아니다"
        age = (now.astimezone(SERVICE_TZ).date() - issued).days if issued else None
        return InstagramQuota(
            usage=graph.data, usage_error=graph.error, token_issued=issued, token_age_days=age,
            token_days_left=max(0, limits.IG_TOKEN_LIFE_DAYS - age) if age is not None else None,
            token_life_days=limits.IG_TOKEN_LIFE_DAYS, token_note=note,
        )

    def _ip_traffic(self, now: datetime) -> IpTraffic:
        return IpTraffic(
            top_1h=self._ips.top_ips(now - timedelta(hours=1), TOP_IPS),
            top_24h=self._ips.top_ips(now - timedelta(hours=24), TOP_IPS),
            request_limit=RequestLimit(rule="R2", requests=R2_REQUESTS, window_seconds=int(R2_WINDOW.total_seconds())),
            rules=[RuleInfo(id=r.id, name=r.name, level=r.level.value, condition=r.condition) for r in RULES],
            cloudflare_rate_limit=limits.CLOUDFLARE_RATE_LIMIT_NOTE,
        )
