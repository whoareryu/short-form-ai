"""숏폼 평가 유스케이스 입출력."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from apps.editing.domain.value_objects.feedback import FeedbackRating, FeedbackReason


class SubmitShortFeedbackCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    short_id: str
    rating: FeedbackRating
    reasons: list[FeedbackReason]  # 아쉬워요일 때만. 좋아요면 빈 목록
    note: str | None = None


class ShortFeedbackDto(BaseModel):
    """내 평가. 화면이 다시 열려도 상태를 보여 준다."""

    rating: str
    reasons: list[str]
    note: str | None
    updated_at: datetime
