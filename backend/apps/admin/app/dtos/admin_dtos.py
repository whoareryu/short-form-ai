"""admin 유스케이스 입출력."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class AdminCall(BaseModel):
    """관리자 API 호출 한 번. 관리자 판정을 거친 호출만 남긴다(로그인 전 401은 사용자가 없다)."""

    actor_user_id: UUID
    denied: bool
    path: str
    status: int
    reveal_target: UUID | None = None  # 이메일 원문 보기면 대상 사용자
    reason: str | None = None  # 원문 보기 사유(선택)
    ip_hash: str | None = None  # 방문 로그와 같은 HMAC. 키가 없으면 None


class AdminMe(BaseModel):
    id: UUID
    nickname: str | None


class LlmCostRow(BaseModel):
    """하루(한국 날짜)·작업 종류 하나의 성공 작업 합계."""

    day: date
    kind: str
    cost_usd: float  # 작업자가 알린 claude 비용 합. 알리지 않은 작업은 빠진다
    jobs: int  # 성공한 작업 수
    unreported_jobs: int  # 비용을 알리지 않은(옛 작업자) 작업 수


class LlmCostReport(BaseModel):
    range: str
    since: datetime
    total_usd: float
    rows: list[LlmCostRow]
