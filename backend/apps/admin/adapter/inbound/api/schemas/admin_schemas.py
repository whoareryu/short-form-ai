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
