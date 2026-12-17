"""숏폼 평가 도메인 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.domain.entities.short_feedback import ShortFeedback
from apps.editing.domain.errors import InvalidValue
from apps.editing.domain.value_objects.feedback import NOTE_MAX_LENGTH, FeedbackRating, FeedbackReason

T0 = datetime(2026, 1, 1, tzinfo=UTC)
G, B = FeedbackRating.GOOD, FeedbackRating.BAD


def submit(rating=B, reasons=(FeedbackReason.BAD_CUT,), note=None, now=T0) -> ShortFeedback:
    return ShortFeedback.submit(project_id=uuid4(), short_id="sh1", rating=rating, reasons=reasons, note=note,
                                output_name="shorts/sh1.mp4", rendered_at=T0, now=now)


def test_reason_values_are_fixed():
    assert [r.value for r in FeedbackReason] == [
        "bad_cut", "bad_subtitle", "bad_blur", "bad_framing", "boring", "other"]
    assert [r.value for r in FeedbackRating] == ["good", "bad"]


def test_submit_bad_with_reasons_and_note():
    f = submit(reasons=(FeedbackReason.BORING, FeedbackReason.BAD_CUT), note="  너무 길어요 ")
    assert f.rating == B and f.reasons == (FeedbackReason.BORING, FeedbackReason.BAD_CUT)
    assert f.note == "너무 길어요"  # 앞뒤 공백을 뗀다
    assert f.output_name == "shorts/sh1.mp4" and f.rendered_at == T0
    assert f.created_at == f.updated_at == T0


def test_bad_without_reason_is_allowed_and_blank_note_is_none():
    f = submit(reasons=(), note="   ")
    assert f.reasons == () and f.note is None


def test_good_cannot_have_reasons():
    with pytest.raises(InvalidValue):
        submit(rating=G)
    assert submit(rating=G, reasons=()).rating == G


def test_reasons_must_be_unique():
    with pytest.raises(InvalidValue):
        submit(reasons=(FeedbackReason.OTHER, FeedbackReason.OTHER))


def test_note_length_limit():
    assert submit(note="가" * NOTE_MAX_LENGTH).note == "가" * NOTE_MAX_LENGTH
    with pytest.raises(InvalidValue):
        submit(note="가" * (NOTE_MAX_LENGTH + 1))
    assert NOTE_MAX_LENGTH == 300


def test_revise_keeps_created_at_and_replaces_the_rest():
    first = submit()
    later = T0 + timedelta(hours=1)
    revised = first.revise(rating=G, reasons=(), note=None, output_name="shorts/sh1.mp4", rendered_at=later,
                           now=later)
    assert (revised.project_id, revised.short_id) == (first.project_id, first.short_id)
    assert revised.rating == G and revised.reasons == () and revised.rendered_at == later
    assert revised.created_at == T0 and revised.updated_at == later
