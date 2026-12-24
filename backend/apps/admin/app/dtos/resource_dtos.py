"""리소스·할당량 유스케이스 입출력. 항목마다 data와 error를 따로 두어 한 항목이 실패해도 나머지는 나간다."""

from datetime import date, datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel

from apps.admin.app.dtos.visit_dtos import RuleInfo

T = TypeVar("T")


class Section(BaseModel, Generic[T]):
    """data가 None이면 error에 이유가 있다."""

    data: T | None = None
    error: str | None = None


class ResourceSettings(BaseModel):
    llm_monthly_budget_usd: float | None  # 설정이 없으면 None
    ig_token_issued: str  # YYYY-MM-DD, 비면 모른다
    worker_alive_seconds: int  # 이 안에 작업자 흔적이 있으면 recent


class ByteUsage(BaseModel):
    used_bytes: int
    total_bytes: int
    percent: float


class DiskUsage(BaseModel):
    label: str  # root(데이터·이미지가 놓인 디스크), backups 등
    path: str
    usage: ByteUsage


class ServerResources(BaseModel):
    scope: Literal["container", "host"]
    scope_note: str
    cpu_percent: float
    cpu_cores: int
    load_avg_1m: float | None
    memory: ByteUsage
    disks: list[DiskUsage]
    boot_time: datetime
    uptime_seconds: int


class WorkerActivity(BaseModel):
    """editing_jobs에 남은 작업자 흔적. 빈 폴링은 어디에도 남지 않는다."""

    last_claimed_at: datetime | None
    last_heartbeat_at: datetime | None  # running 작업의 마지막 갱신(heartbeat)
    last_finished_at: datetime | None  # 성공 보고(complete)의 마지막 시각
    running_jobs: int
    live_leases: int  # 리스가 남은 running 작업 수
    worker_ids: list[str]  # running 작업을 가진 작업자


class WorkerStatus(BaseModel):
    state: Literal["busy", "recent", "unknown"]  # 처리 중, 최근 흔적 있음, 흔적 없음(쉬는지 꺼졌는지 모름)
    last_seen_at: datetime | None
    activity: WorkerActivity
    alive_window_seconds: int
    gpu: None = None
    gpu_reason: str


class JobQueue(BaseModel):
    counts: dict[str, int]  # 상태별(queued·running·succeeded·failed)
    oldest_queued_at: datetime | None
    oldest_wait_seconds: int | None


class PrefixUsage(BaseModel):
    prefix: str
    objects: int
    bytes: int


class StorageUsage(BaseModel):
    objects: int
    bytes: int
    top_prefixes: list[PrefixUsage]
    truncated: bool  # 목록 상한에 걸려 일부만 셌다
    measured_at: datetime  # 캐시라면 실제로 센 시각


class StorageReport(BaseModel):
    objects: int
    bytes: int
    top_prefixes: list[PrefixUsage]
    truncated: bool
    measured_at: datetime
    free_limit_bytes: int
    free_limit_percent: float


class LlmUsage(BaseModel):
    month_since: datetime
    month_usd: float
    today_usd: float
    month_jobs: int
    month_unreported_jobs: int
    monthly_limit_usd: float | None
    month_percent: float | None


class UsageMetrics(BaseModel):
    """그래프 응답 헤더의 사용률(%). business는 type(instagram 등)이 붙는다."""

    type: str | None = None
    call_count: int | None = None
    total_cputime: int | None = None
    total_time: int | None = None
    estimated_time_to_regain_access: int | None = None  # 분


class GraphUsage(BaseModel):
    app: UsageMetrics | None  # X-App-Usage
    business: list[UsageMetrics]  # X-Business-Use-Case-Usage
    measured_at: datetime


class InstagramQuota(BaseModel):
    usage: GraphUsage | None
    usage_error: str | None
    token_issued: date | None
    token_age_days: int | None
    token_days_left: int | None
    token_life_days: int
    token_note: str | None  # 발급일을 모를 때 이유


class IpCount(BaseModel):
    ip_hash: str | None  # ACCESS_LOG_IP_KEY가 없으면 None이고 ip_prefix로 묶인다
    ip_prefix: str | None
    requests: int


class RequestLimit(BaseModel):
    rule: str
    requests: int
    window_seconds: int


class IpTraffic(BaseModel):
    top_1h: list[IpCount]
    top_24h: list[IpCount]
    request_limit: RequestLimit  # 요청 급증 감지(R2) 문턱
    rules: list[RuleInfo]
    cloudflare_rate_limit: str


class FixedLimit(BaseModel):
    service: str
    item: str
    limit: int
    unit: str
    source: str


class ResourcesReport(BaseModel):
    generated_at: datetime
    server: Section[ServerResources]
    worker: Section[WorkerStatus]
    queue: Section[JobQueue]
    storage: Section[StorageReport]
    llm: Section[LlmUsage]
    instagram: Section[InstagramQuota]
    ip_traffic: Section[IpTraffic]
    fixed_limits: list[FixedLimit]
