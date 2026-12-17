"""admin API 요청·응답 형식."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

InsightRange = Literal["today", "7d", "30d"]


class AdminMeResponse(BaseModel):
    """관리자면 200. 아니면 403 admin_only, 로그인하지 않았으면 401."""

    id: UUID
    nickname: str | None


class ErrorBody(BaseModel):
    """401·403·404 오류 본문. 실제 본문은 core의 HTTP 매니저가 만든다."""

    error: str
    detail: str


class AdminValidationErrorResponse(BaseModel):
    """422 요청 검증 오류. 공통 본문 {error, detail}(FastAPI 기본 HTTPValidationError 형식을 쓰지 않는다)."""

    error: str
    detail: list[dict[str, Any]] | str


class LlmCostRowResponse(BaseModel):
    day: date  # 한국 날짜
    kind: str  # 작업 종류(preprocess, analyze, plan, render, compose, promo_render)
    cost_usd: float
    jobs: int
    unreported_jobs: int  # 비용을 알리지 않은 옛 작업자의 성공 작업 수


class LlmCostsResponse(BaseModel):
    """작업자가 complete로 알린 claude 비용(봉투 total_cost_usd) 합. 청구서와 다를 수 있다."""

    range: str
    since: datetime
    total_usd: float
    rows: list[LlmCostRowResponse]


class FeedbackReasonCountResponse(BaseModel):
    reason: str  # bad_cut, bad_subtitle, bad_blur, bad_framing, boring, other
    count: int


class FeedbackRowResponse(BaseModel):
    project_id: UUID
    short_id: str
    rating: str  # good | bad
    reasons: list[str]
    note: str | None  # 사용자가 쓴 자유 메모. 90일 지나면 지운다(평가·이유는 남는다)
    training_consent: bool  # 프로젝트 소유자가 AI 개선(평가 세트·학습)에 쓰는 데 동의했는지
    updated_at: datetime


class FeedbackReportResponse(BaseModel):
    """숏폼 평가. 기간은 마지막으로 남기거나 고친 시각(updated_at)으로 자른다."""

    range: str
    since: datetime
    consent_only: bool  # true면 AI 개선에 동의한 프로젝트의 평가만 셌다
    total: int
    good: int
    bad: int
    good_ratio: float | None  # good / total. 평가가 없으면 null
    reasons: list[FeedbackReasonCountResponse]  # 아쉬워요 이유별 수, 많은 것부터
    recent: list[FeedbackRowResponse]  # 최근 50개, 최근 것부터


class CustomerStatsResponse(BaseModel):
    projects: int
    video_projects: int
    photo_projects: int
    done: int
    failed: int
    shorts: int
    uploaded_bytes: int
    live_sessions: int


class CustomerResponse(BaseModel):
    """이메일은 가린 값만. 이름은 넣지 않는다."""

    id: UUID
    nickname: str | None
    email_masked: str | None
    provider: str
    created_at: datetime
    last_login_at: datetime
    last_active_at: datetime
    stats: CustomerStatsResponse


class CustomerPageResponse(BaseModel):
    items: list[CustomerResponse]
    next_cursor: str | None


class CustomerProjectResponse(BaseModel):
    """파일 이름·자막·등장인물·요청문은 보내지 않는다."""

    id: UUID
    kind: str
    status: str
    failed_stage: str | None
    created_at: datetime


class CustomerDetailResponse(BaseModel):
    customer: CustomerResponse
    projects: list[CustomerProjectResponse]


class RevealEmailRequest(BaseModel):
    reason: str | None = Field(None, min_length=1, max_length=100)


class RevealedEmailResponse(BaseModel):
    email: str | None


class DailyCountResponse(BaseModel):
    day: date
    signups: int
    video_projects: int
    photo_projects: int


class ProjectTotalsResponse(BaseModel):
    projects: int
    video_projects: int
    photo_projects: int
    done: int
    failed: int
    uploaded_bytes: int


class FailureCountResponse(BaseModel):
    failed_stage: str | None
    failure_code: str | None
    count: int


class RetryCountResponse(BaseModel):
    retry_count: int
    projects: int


class JobStageStatsResponse(BaseModel):
    """시간은 초. 표본이 없으면 null."""

    kind: str
    jobs: int
    succeeded: int
    failed: int
    pending: int
    retried: int
    wait_p50: float | None
    wait_p90: float | None
    run_p50: float | None
    run_p90: float | None


class InsightsResponse(BaseModel):
    range: InsightRange
    since: datetime
    signups: int
    active_users_7d: int
    completion_rate: float | None
    totals: ProjectTotalsResponse
    daily: list[DailyCountResponse]
    failures: list[FailureCountResponse]
    retries: list[RetryCountResponse]
    jobs: list[JobStageStatsResponse]


class WeeklyReportResponse(BaseModel):
    week: str
    start: str
    end: str
    posts: int
    linked: int
    baseline_views: float | None
    suggest: dict[str, str | None]


class WeeklyReportsResponse(BaseModel):
    connected: bool
    reports: list[WeeklyReportResponse]


class VisitDayResponse(BaseModel):
    day: date  # 한국 날짜
    visits: int  # 화면 비콘 수
    api_requests: int  # API 요청 수


class PathCountResponse(BaseModel):
    path: str
    count: int


class ReferrerCountResponse(BaseModel):
    host: str
    count: int


class CountryCountResponse(BaseModel):
    country: str  # 모르면 "??"
    count: int


class VisitsResponse(BaseModel):
    """방문 수(기간의 모든 한국 날짜, 빈 날 0)와 비콘 상위 경로 20·참조 도메인 10·국가별 수."""

    range: str
    since: datetime
    days: list[VisitDayResponse]
    top_paths: list[PathCountResponse]
    top_referrers: list[ReferrerCountResponse]
    countries: list[CountryCountResponse]


SecurityLevel = Literal["high", "warning", "info"]


class LevelCountsResponse(BaseModel):
    high: int
    warning: int
    info: int


class RuleResponse(BaseModel):
    id: str  # R1~R6
    name: str
    level: SecurityLevel  # 기본 등급
    condition: str  # 사람이 읽는 문턱 설명


class FindingResponse(BaseModel):
    rule: str
    level: SecurityLevel
    ip_hash: str | None  # 키가 없는 줄은 ip_prefix로 묶고 null
    ip_prefix: str | None
    country: str | None
    first_at: datetime
    last_at: datetime
    count: int
    sample_paths: list[str]  # 최대 3개, 최근 것부터
    ua: str | None


class SecurityResponse(BaseModel):
    """감지 결과. findings는 등급(high→warning→info) 다음 last_at 내림차순."""

    hours: int
    since: datetime
    counts: LevelCountsResponse
    rules: list[RuleResponse]
    findings: list[FindingResponse]
    truncated: bool  # 줄 수 상한(20만)을 넘어 최근 쪽만 판정했으면 true


class IpRequestResponse(BaseModel):
    at: datetime
    method: str
    path: str
    status: int
    event: str | None
    ua: str | None
    country: str | None
    source: str  # api·beacon


class IpRequestsResponse(BaseModel):
    ip_hash: str
    rows: list[IpRequestResponse]  # 최근 100건, 최근 것부터
