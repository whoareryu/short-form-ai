"""admin API 요청·응답 형식."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AdminMeResponse(BaseModel):
    """관리자면 200. 아니면 403 admin_only, 로그인하지 않았으면 401."""

    id: UUID
    nickname: str | None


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
