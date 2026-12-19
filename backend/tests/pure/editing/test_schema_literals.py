"""API schema의 Literal 값이 도메인 열거형과 같은지 검사한다(OpenAPI 표류 방지)."""

from typing import get_args

import pytest

from apps.editing.adapter.inbound.api.schemas.job_schemas import FailReasonName, JobKindName
from apps.editing.adapter.inbound.api.schemas.project_schemas import (
    FailureCodeName,
    FeedbackRatingName,
    FeedbackReasonName,
    MediaKindName,
    ProjectKindName,
    ProjectStatusName,
    PromptNoteStatusName,
    SubtitleStyleName,
)
from apps.editing.domain.value_objects.feedback import FeedbackRating, FeedbackReason
from apps.editing.domain.value_objects.prompt_note import PromptNoteStatus
from apps.editing.domain.value_objects.statuses import (
    FailureCode,
    JobKind,
    MediaKind,
    ProjectKind,
    ProjectStatus,
    SubtitleStyle,
)


@pytest.mark.parametrize("literal, enum", [
    (ProjectStatusName, ProjectStatus),
    (MediaKindName, MediaKind),
    (SubtitleStyleName, SubtitleStyle),
    (FailureCodeName, FailureCode),
    (JobKindName, JobKind),
    (ProjectKindName, ProjectKind),
    (FeedbackRatingName, FeedbackRating),
    (FeedbackReasonName, FeedbackReason),
    (PromptNoteStatusName, PromptNoteStatus),
])
def test_literal_matches_domain_enum(literal, enum):
    assert get_args(literal) == tuple(e.value for e in enum)


def test_worker_fail_reasons_are_failure_codes():
    assert set(get_args(FailReasonName)) <= {c.value for c in FailureCode}
