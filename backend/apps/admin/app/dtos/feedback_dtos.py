"""숏폼 평가 집계 입출력."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class FeedbackCounts(BaseModel):
    good: int
    bad: int
    reasons: dict[str, int]  # 아쉬워요 이유별 수, 많은 것부터


class FeedbackRow(BaseModel):
    project_id: UUID
    short_id: str
    rating: str
    reasons: list[str]
    note: str | None  # 사용자가 쓴 자유 메모. 90일 지나면 지운다
    training_consent: bool  # 프로젝트 소유자가 AI 개선에 쓰는 데 동의했는지
    updated_at: datetime


class FeedbackReport(BaseModel):
    range: str
    since: datetime
    consent_only: bool  # 동의한 프로젝트의 평가만 셌는지
    total: int
    good: int
    bad: int
    good_ratio: float | None  # 평가가 없으면 None
    reasons: dict[str, int]
    recent: list[FeedbackRow]
