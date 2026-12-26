"""GET /api/v1/admin/resources 응답 형식. 항목마다 {data, error}: data가 null이면 error에 이유가 있다."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from apps.admin.adapter.inbound.api.schemas.admin_schemas import RuleResponse


class ByteUsageResponse(BaseModel):
    used_bytes: int
    total_bytes: int
    percent: float


class DiskUsageResponse(BaseModel):
    label: str = Field(description="root(docker 데이터·DB 볼륨이 놓인 디스크), backups(마이그레이션 직전 DB 백업)")
    path: str
    usage: ByteUsageResponse


class ServerResponse(BaseModel):
    scope: Literal["container", "host"] = Field(description="container면 컨테이너 안에서 읽은 값(scope_note 참고)")
    scope_note: str
    cpu_percent: float
    cpu_cores: int
    load_avg_1m: float | None
    memory: ByteUsageResponse
    disks: list[DiskUsageResponse]
    boot_time: datetime
    uptime_seconds: int


class ServerSection(BaseModel):
    data: ServerResponse | None
    error: str | None


class WorkerActivityResponse(BaseModel):
    last_claimed_at: datetime | None
    last_heartbeat_at: datetime | None
    last_finished_at: datetime | None
    running_jobs: int
    live_leases: int
    worker_ids: list[str]


class WorkerResponse(BaseModel):
    state: Literal["busy", "recent", "unknown"] = Field(
        description="busy: 리스가 남은 작업 처리 중, recent: alive_window_seconds 안에 흔적, unknown: 흔적 없음")
    last_seen_at: datetime | None
    activity: WorkerActivityResponse
    alive_window_seconds: int
    gpu: None = Field(description="GPU 사용률. 작업자 계약에 없어 늘 null")
    gpu_reason: str


class WorkerSection(BaseModel):
    data: WorkerResponse | None
    error: str | None


class QueueResponse(BaseModel):
    counts: dict[str, int] = Field(description="queued·running·succeeded·failed 수")
    oldest_queued_at: datetime | None
    oldest_wait_seconds: int | None


class QueueSection(BaseModel):
    data: QueueResponse | None
    error: str | None


class PrefixUsageResponse(BaseModel):
    prefix: str
    objects: int
    bytes: int


class StorageResponse(BaseModel):
    objects: int
    bytes: int
    top_prefixes: list[PrefixUsageResponse]
    truncated: bool = Field(description="목록 상한에 걸려 일부만 셌다")
    measured_at: datetime = Field(description="실제로 센 시각(5분 캐시)")
    free_limit_bytes: int
    free_limit_percent: float


class StorageSection(BaseModel):
    data: StorageResponse | None
    error: str | None


class LlmResponse(BaseModel):
    month_since: datetime
    month_usd: float
    today_usd: float
    month_jobs: int
    month_unreported_jobs: int
    monthly_limit_usd: float | None = Field(description="설정 LLM_MONTHLY_BUDGET_USD. 없으면 null")
    month_percent: float | None


class LlmSection(BaseModel):
    data: LlmResponse | None
    error: str | None


class UsageMetricsResponse(BaseModel):
    type: str | None
    call_count: int | None
    total_cputime: int | None
    total_time: int | None
    estimated_time_to_regain_access: int | None


class GraphUsageResponse(BaseModel):
    app: UsageMetricsResponse | None = Field(description="X-App-Usage(%)")
    business: list[UsageMetricsResponse] = Field(description="X-Business-Use-Case-Usage(%)")
    measured_at: datetime = Field(description="실제로 부른 시각(1분 캐시)")


class InstagramResponse(BaseModel):
    usage: GraphUsageResponse | None
    usage_error: str | None
    token_issued: date | None
    token_age_days: int | None
    token_days_left: int | None
    token_life_days: int
    token_note: str | None


class InstagramSection(BaseModel):
    data: InstagramResponse | None
    error: str | None


class IpCountResponse(BaseModel):
    ip_hash: str | None
    ip_prefix: str | None
    requests: int


class RequestLimitResponse(BaseModel):
    rule: str
    requests: int
    window_seconds: int


class IpTrafficResponse(BaseModel):
    top_1h: list[IpCountResponse]
    top_24h: list[IpCountResponse]
    request_limit: RequestLimitResponse
    rules: list[RuleResponse]
    cloudflare_rate_limit: str


class IpTrafficSection(BaseModel):
    data: IpTrafficResponse | None
    error: str | None


class FixedLimitResponse(BaseModel):
    service: str
    item: str
    limit: int
    unit: str
    source: str


class ResourcesResponse(BaseModel):
    generated_at: datetime
    server: ServerSection
    worker: WorkerSection
    queue: QueueSection
    storage: StorageSection
    llm: LlmSection
    instagram: InstagramSection
    ip_traffic: IpTrafficSection
    fixed_limits: list[FixedLimitResponse]
