"""ShortFeedback ↔ ORM 변환."""

from typing import Any

from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortFeedbackOrm
from apps.editing.domain.entities.short_feedback import ShortFeedback
from apps.editing.domain.value_objects.feedback import FeedbackRating, FeedbackReason


def to_values(f: ShortFeedback) -> dict[str, Any]:
    """upsert에 넣을 열 값."""
    return {
        "project_id": f.project_id,
        "short_id": f.short_id,
        "rating": f.rating.value,
        "reasons": [r.value for r in f.reasons],
        "note": f.note,
        "output_name": f.output_name,
        "rendered_at": f.rendered_at,
        "created_at": f.created_at,
        "updated_at": f.updated_at,
    }


def to_entity(row: ShortFeedbackOrm) -> ShortFeedback:
    return ShortFeedback(
        project_id=row.project_id,
        short_id=row.short_id,
        rating=FeedbackRating(row.rating),
        reasons=tuple(FeedbackReason(r) for r in row.reasons),
        note=row.note,
        output_name=row.output_name,
        rendered_at=row.rendered_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
