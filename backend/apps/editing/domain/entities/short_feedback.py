"""숏폼 평가. 프로젝트와 다른 Aggregate이고 (project_id, short_id)로 찾는다."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from apps.editing.domain.errors import InvalidValue
from apps.editing.domain.value_objects.feedback import NOTE_MAX_LENGTH, FeedbackRating, FeedbackReason


@dataclass(frozen=True)
class ShortFeedback:
    """프로젝트 소유자가 숏폼 하나에 남긴 평가. 숏폼마다 하나이고 다시 보내면 덮어쓴다(revise).

    재렌더로 영상이 바뀌어도 평가는 남는다. 어느 렌더에 대한 평가인지 그때의 output_name·rendered_at을 둔다
    (재렌더는 같은 출력 이름을 쓰므로 구별은 rendered_at으로 한다. 이 값이 생기기 전에 만든 숏폼은 None)."""

    project_id: UUID
    short_id: str
    rating: FeedbackRating
    reasons: tuple[FeedbackReason, ...]
    note: str | None
    output_name: str
    rendered_at: datetime | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if self.rating == FeedbackRating.GOOD and self.reasons:
            raise InvalidValue("좋아요에는 이유를 고르지 않는다")
        if len(set(self.reasons)) != len(self.reasons):
            raise InvalidValue("같은 이유를 여러 번 고를 수 없다")
        note = (self.note or "").strip() or None
        if note is not None and len(note) > NOTE_MAX_LENGTH:
            raise InvalidValue(f"메모는 {NOTE_MAX_LENGTH}자까지다")
        object.__setattr__(self, "reasons", tuple(self.reasons))
        object.__setattr__(self, "note", note)

    @classmethod
    def submit(cls, *, project_id: UUID, short_id: str, rating: FeedbackRating, reasons: Sequence[FeedbackReason],
               note: str | None, output_name: str, rendered_at: datetime | None, now: datetime) -> "ShortFeedback":
        return cls(project_id, short_id, rating, tuple(reasons), note, output_name, rendered_at, now, now)

    def revise(self, *, rating: FeedbackRating, reasons: Sequence[FeedbackReason], note: str | None,
               output_name: str, rendered_at: datetime | None, now: datetime) -> "ShortFeedback":
        """처음 남긴 시각(created_at)만 두고 나머지를 바꾼다."""
        return replace(self, rating=rating, reasons=tuple(reasons), note=note, output_name=output_name,
                       rendered_at=rendered_at, updated_at=now)
