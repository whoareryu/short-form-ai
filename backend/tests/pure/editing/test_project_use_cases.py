"""프로젝트 유스케이스 테스트."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from apps.editing.app.dtos.project_dtos import (
    ConfirmTranscriptCommand,
    CreateProjectCommand,
    SegmentEdit,
    SelectProtagonistCommand,
)
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    ConfirmTranscriptService,
    CreateProjectService,
    GetProjectService,
    GetTranscriptService,
    ListShortsService,
    SelectProtagonistService,
)
from apps.editing.domain.errors import (
    InvalidStateTransition,
    InvalidUpload,
    ProjectNotFound,
    UnknownPerson,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import (
    JobKind,
    JobStatus,
    MediaKind,
    ProjectStatus,
    SubtitleStyle,
)
from apps.editing.domain.value_objects.transcript import TranscriptSegment
from tests.pure.editing.fakes import (
    SETTINGS,
    FakeObjectStorage,
    FixedClock,
    InMemoryJobRepository,
    InMemoryProjectRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def create(self, size: int = 100):
        service = CreateProjectService(self.projects, self.storage, self.clock, SETTINGS)
        return service.execute(CreateProjectCommand(filename="a.mp4", content_type="video/mp4", size_bytes=size))

    def complete_upload(self, project_id):
        return CompleteUploadService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(project_id)

    def uploaded(self):
        pid = self.create().project.id
        self.storage.sizes[self.projects.get(pid).source_key] = 100
        self.complete_upload(pid)
        return self.projects.get(pid)


@pytest.fixture
def env() -> Env:
    return Env()


def test_create_project(env):
    created = env.create()
    project = env.projects.get(created.project.id)
    assert created.project.status == "awaiting_upload"
    assert created.upload_url == f"https://fake/put/{project.source_key}"
    assert created.upload_headers == {"Content-Type": "video/mp4"}
    assert env.storage.put_content_types[project.source_key] == "video/mp4"
    assert env.storage.put_content_lengths[project.source_key] == 100
    assert created.project.created_at == T0


def test_create_project_respects_max_size(env):
    with pytest.raises(InvalidUpload):
        env.create(size=SETTINGS.max_upload_bytes + 1)


def test_complete_upload_creates_preprocess_job(env):
    pid = env.create().project.id
    env.storage.sizes[env.projects.get(pid).source_key] = 100
    dto = env.complete_upload(pid)
    assert dto.status == "preprocessing"
    [job] = env.jobs.for_project(pid)
    assert job.kind == JobKind.PREPROCESS and job.status == JobStatus.QUEUED
    assert job.payload == {} and job.max_attempts == SETTINGS.job_max_attempts


def test_complete_upload_missing_object(env):
    pid = env.create().project.id
    with pytest.raises(UploadIncomplete):
        env.complete_upload(pid)
    assert env.jobs.items == {}


def test_complete_upload_twice(env):
    project = env.uploaded()
    with pytest.raises(InvalidStateTransition):
        env.complete_upload(project.id)


def test_not_found(env):
    with pytest.raises(ProjectNotFound):
        GetProjectService(env.projects, env.storage, SETTINGS).execute(uuid4())
    with pytest.raises(ProjectNotFound):
        env.complete_upload(uuid4())


def test_get_project_includes_thumbnail_urls(env):
    project = env.uploaded()
    project.record_preprocessing(MediaKind.SPEECH, [Person("p1", "persons/p1.jpg")], T0)
    dto = GetProjectService(env.projects, env.storage, SETTINGS).execute(project.id)
    assert dto.media_kind == "speech"
    assert dto.persons[0].person_id == "p1"
    assert dto.persons[0].thumbnail_url == f"https://fake/get/projects/{project.id}/artifacts/persons/p1.jpg"


def awaiting_protagonist(env, media_kind=MediaKind.SPEECH):
    project = env.uploaded()
    project.record_preprocessing(media_kind, [Person("p1", "persons/p1.jpg")], T0)
    return project


def select(env, project_id, person_id="p1", blur=True):
    service = SelectProtagonistService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    return service.execute(SelectProtagonistCommand(project_id=project_id, person_id=person_id, blur_enabled=blur))


def test_select_protagonist_creates_analyze_job(env):
    project = awaiting_protagonist(env)
    dto = select(env, project.id)
    assert dto.status == "analyzing" and dto.protagonist_person_id == "p1" and dto.blur_enabled
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.ANALYZE
    assert job.payload == {"media_kind": "speech", "protagonist_person_id": "p1", "blur_enabled": True}


def test_select_unknown_person(env):
    project = awaiting_protagonist(env)
    with pytest.raises(UnknownPerson):
        select(env, project.id, person_id="zz")
    assert len(env.jobs.for_project(project.id)) == 1


def test_select_in_wrong_state(env):
    project = env.uploaded()
    with pytest.raises(InvalidStateTransition):
        select(env, project.id)


def reviewing(env):
    project = awaiting_protagonist(env)
    select(env, project.id)
    project.record_analysis([TranscriptSegment("s1", 0, 1, "hi"), TranscriptSegment("s2", 1, 2, "yo")], T0)
    return project


def test_get_transcript(env):
    project = reviewing(env)
    segments = GetTranscriptService(env.projects).execute(project.id)
    assert [(s.segment_id, s.start, s.end, s.text) for s in segments] == [("s1", 0, 1, "hi"), ("s2", 1, 2, "yo")]


def test_confirm_transcript_creates_plan_job(env):
    project = reviewing(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    dto = service.execute(ConfirmTranscriptCommand(project_id=project.id, edits=[SegmentEdit(segment_id="s2", text="YO")]))
    assert dto.status == "planning"
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.PLAN
    assert job.payload == {
        "media_kind": "speech",
        "transcript": [
            {"segment_id": "s1", "start": 0, "end": 1, "text": "hi"},
            {"segment_id": "s2", "start": 1, "end": 2, "text": "YO"},
        ],
    }


def test_confirm_transcript_wrong_state(env):
    project = awaiting_protagonist(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    with pytest.raises(InvalidStateTransition):
        service.execute(ConfirmTranscriptCommand(project_id=project.id, edits=[]))


def test_list_shorts_with_download_urls(env):
    project = reviewing(env)
    project.confirm_transcript({}, T0)
    project.record_plan([Short("a", 0, "A", SubtitleStyle.HIGHLIGHT, 0, 5, {}),
                         Short("b", 1, "B", SubtitleStyle.FULL_SUBTITLE, 5, 9, {})], T0)
    service = ListShortsService(env.projects, env.storage, SETTINGS)
    assert [s.download_url for s in service.execute(project.id)] == [None, None]
    project.record_render({"a": "out/a.mp4", "b": "out/b.mp4"}, T0)
    shorts = service.execute(project.id)
    assert [(s.short_id, s.index, s.title, s.style) for s in shorts] == [
        ("a", 0, "A", "highlight"), ("b", 1, "B", "full_subtitle")]
    assert shorts[0].download_url == f"https://fake/get/projects/{project.id}/artifacts/out/a.mp4"


def test_mutating_use_cases_lock_the_project(env):
    pid = env.create().project.id
    env.storage.sizes[env.projects.get(pid).source_key] = 100
    env.complete_upload(pid)
    assert env.projects.locked == {pid}

    env.projects.locked.clear()
    project = env.projects.get(pid)
    project.record_preprocessing(MediaKind.SPEECH, [Person("p1", "persons/p1.jpg")], T0)
    select(env, pid)
    assert env.projects.locked == {pid}

    env.projects.locked.clear()
    project.record_analysis([TranscriptSegment("s1", 0, 1, "hi")], T0)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    service.execute(ConfirmTranscriptCommand(project_id=pid, edits=[]))
    assert env.projects.locked == {pid}
