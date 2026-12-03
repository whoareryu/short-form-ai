"""Project 상태 머신 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import (
    InvalidArtifactName,
    InvalidStateTransition,
    InvalidUpload,
    InvalidValue,
    UnknownPerson,
    UnknownSegment,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import MediaKind, ProjectStatus, SubtitleStyle
from apps.editing.domain.value_objects.transcript import TranscriptSegment

T0 = datetime(2026, 1, 1, tzinfo=UTC)
T1 = T0 + timedelta(minutes=1)
S = ProjectStatus


def new_project(**kw) -> Project:
    base = dict(project_id=uuid4(), filename="a.mp4", content_type="video/mp4", size_bytes=100,
                max_size_bytes=1000, now=T0)
    return Project.create(**{**base, **kw})


def short(i: int) -> Short:
    return Short(f"sh{i}", i, f"t{i}", SubtitleStyle.FULL_SUBTITLE, 0, 5, {})


PERSONS = [Person("p1", "persons/p1.jpg"), Person("p2", "persons/p2.jpg")]
SEGMENTS = [TranscriptSegment("s1", 0, 1, "hello"), TranscriptSegment("s2", 1, 2, "world")]


def at(status: ProjectStatus, media_kind: MediaKind = MediaKind.SPEECH) -> Project:
    """원하는 상태까지 정상 경로로 진행한 프로젝트."""
    p = new_project()
    steps = [
        (S.UPLOADED, lambda: p.mark_uploaded(100, T1)),
        (S.PREPROCESSING, lambda: p.start_preprocessing(T1)),
        (S.AWAITING_PROTAGONIST, lambda: p.record_preprocessing(media_kind, PERSONS, T1)),
        (S.ANALYZING, lambda: p.select_protagonist("p1", True, T1)),
        (S.AWAITING_TRANSCRIPT_REVIEW,
         lambda: p.record_analysis(SEGMENTS if media_kind == MediaKind.SPEECH else [], T1)),
        (S.PLANNING, lambda: p.confirm_transcript({}, T1)),
        (S.RENDERING, lambda: p.record_plan([short(0), short(1)], T1)),
        (S.DONE, lambda: p.record_render({"sh0": "out/0.mp4", "sh1": "out/1.mp4"}, T1)),
    ]
    for target, step in steps:
        if p.status == status:
            break
        if target == S.PLANNING and p.status == S.PLANNING:
            continue
        step()
    assert p.status == status
    return p


def test_create_defaults_and_keys():
    pid = uuid4()
    p = new_project(project_id=pid)
    assert p.id == pid and p.status == S.AWAITING_UPLOAD
    assert p.created_at == p.updated_at == T0
    assert p.persons == () and p.transcript == () and p.shorts == ()
    assert p.media_kind is None and p.protagonist_person_id is None and p.failure_reason is None
    assert p.source_key == f"projects/{pid}/source"
    assert p.artifact_key("persons/p1.jpg") == f"projects/{pid}/artifacts/persons/p1.jpg"
    with pytest.raises(InvalidArtifactName):
        p.artifact_key("../source")


@pytest.mark.parametrize(
    "kw",
    [{"filename": ""}, {"filename": "a" * 256}, {"content_type": "image/png"}, {"size_bytes": 0},
     {"size_bytes": 1001}, {"content_type": "video/x\r\nX-Evil: 1"}, {"content_type": "video/../text/html"},
     {"content_type": "video/"}, {"content_type": "video/mp4; x=1"}, {"content_type": "video/" + "a" * 102}],
)
def test_create_rejects_bad_upload(kw):
    with pytest.raises(InvalidUpload):
        new_project(**kw)


def test_create_accepts_limits():
    assert new_project(filename="a" * 255, size_bytes=1000).size_bytes == 1000


@pytest.mark.parametrize("content_type", ["video/mp4", "video/quicktime", "video/x-matroska",
                                          "video/vnd.dlna.mpeg-tts", "video/3gpp2"])
def test_create_accepts_video_mime_types(content_type):
    assert new_project(content_type=content_type).content_type == content_type


def test_mark_uploaded():
    p = new_project()
    with pytest.raises(UploadIncomplete):
        p.mark_uploaded(None, T1)
    with pytest.raises(UploadIncomplete):
        p.mark_uploaded(99, T1)
    p.mark_uploaded(100, T1)
    assert p.status == S.UPLOADED and p.updated_at == T1
    with pytest.raises(InvalidStateTransition):
        p.mark_uploaded(100, T1)


def test_start_preprocessing_requires_uploaded():
    with pytest.raises(InvalidStateTransition):
        new_project().start_preprocessing(T1)


def test_record_preprocessing():
    p = at(S.AWAITING_PROTAGONIST)
    assert p.media_kind == MediaKind.SPEECH and p.persons == tuple(PERSONS)
    q = at(S.PREPROCESSING)
    with pytest.raises(InvalidValue):
        q.record_preprocessing(MediaKind.SPEECH, [PERSONS[0], PERSONS[0]], T1)
    with pytest.raises(InvalidStateTransition):
        at(S.UPLOADED).record_preprocessing(MediaKind.SPEECH, [], T1)


def test_select_protagonist():
    p = at(S.AWAITING_PROTAGONIST)
    with pytest.raises(UnknownPerson):
        p.select_protagonist("nobody", True, T1)
    p.select_protagonist(None, False, T1)
    assert p.status == S.ANALYZING and p.protagonist_person_id is None and p.blur_enabled is False
    with pytest.raises(InvalidStateTransition):
        p.select_protagonist(None, False, T1)


def test_record_analysis_speech():
    p = at(S.ANALYZING)
    with pytest.raises(InvalidValue):
        p.record_analysis([SEGMENTS[0], SEGMENTS[0]], T1)
    p.record_analysis(SEGMENTS, T1)
    assert p.status == S.AWAITING_TRANSCRIPT_REVIEW and p.transcript == tuple(SEGMENTS)


def test_record_analysis_silent_goes_to_planning():
    p = at(S.ANALYZING, MediaKind.SILENT)
    with pytest.raises(InvalidValue):
        p.record_analysis(SEGMENTS, T1)
    p.record_analysis([], T1)
    assert p.status == S.PLANNING


def test_record_analysis_requires_analyzing():
    with pytest.raises(InvalidStateTransition):
        at(S.AWAITING_PROTAGONIST).record_analysis([], T1)


def test_confirm_transcript_edits_text_only():
    p = at(S.AWAITING_TRANSCRIPT_REVIEW)
    with pytest.raises(UnknownSegment):
        p.confirm_transcript({"zz": "x"}, T1)
    p.confirm_transcript({"s2": "WORLD"}, T1)
    assert p.status == S.PLANNING
    assert p.transcript == (SEGMENTS[0], TranscriptSegment("s2", 1, 2, "WORLD"))
    with pytest.raises(InvalidStateTransition):
        p.confirm_transcript({}, T1)


def test_record_plan():
    p = at(S.PLANNING)
    with pytest.raises(InvalidValue):
        p.record_plan([], T1)
    with pytest.raises(InvalidValue):
        p.record_plan([short(0), Short("sh0", 1, "t", SubtitleStyle.HIGHLIGHT, 0, 1, {})], T1)
    with pytest.raises(InvalidValue):
        p.record_plan([short(1)], T1)
    p.record_plan([short(0), short(1)], T1)
    assert p.status == S.RENDERING and p.shorts == (short(0), short(1))
    with pytest.raises(InvalidStateTransition):
        p.record_plan([short(0)], T1)


def test_record_render():
    p = at(S.RENDERING)
    with pytest.raises(InvalidValue):
        p.record_render({"sh0": "out/0.mp4"}, T1)
    with pytest.raises(InvalidValue):
        p.record_render({"sh0": "a", "sh1": "b", "zz": "c"}, T1)
    with pytest.raises(InvalidArtifactName):
        p.record_render({"sh0": "../a", "sh1": "b"}, T1)
    assert p.status == S.RENDERING
    p.record_render({"sh0": "out/0.mp4", "sh1": "out/1.mp4"}, T1)
    assert p.status == S.DONE
    assert [s.output_name for s in p.shorts] == ["out/0.mp4", "out/1.mp4"]


def test_record_render_requires_rendering():
    with pytest.raises(InvalidStateTransition):
        at(S.PLANNING).record_render({}, T1)


@pytest.mark.parametrize("status", [s for s in S if s not in (S.DONE, S.FAILED)])
def test_fail_from_active_states(status):
    p = at(status)
    p.fail("boom", T1)
    assert p.status == S.FAILED and p.failure_reason == "boom" and p.updated_at == T1


@pytest.mark.parametrize("status", [S.DONE])
def test_fail_from_done_rejected(status):
    with pytest.raises(InvalidStateTransition):
        at(status).fail("x", T1)


def test_fail_twice_rejected():
    p = new_project()
    p.fail("x", T1)
    with pytest.raises(InvalidStateTransition):
        p.fail("y", T1)


def test_state_is_read_only():
    p = new_project()
    with pytest.raises(AttributeError):
        p.status = S.DONE  # type: ignore[misc]
