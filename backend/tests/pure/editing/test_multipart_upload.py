"""나눠 올리기(멀티파트 업로드) 파트 계획과 유스케이스 테스트."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from apps.editing.app.dtos.multipart_upload_dtos import CompleteMultipartUploadCommand, UploadedPart
from apps.editing.app.dtos.project_dtos import CreatePhotoProjectCommand, CreateProjectCommand, PhotoInput
from apps.editing.app.use_cases.multipart_upload_use_cases import (
    AbortMultipartUploadService,
    CompleteMultipartUploadService,
    SignUploadPartsService,
    StartMultipartUploadService,
)
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    CreatePhotoProjectService,
    CreateProjectService,
)
from apps.editing.domain.errors import (
    InvalidStateTransition,
    InvalidUpload,
    ProjectNotFound,
    TooManyActiveProjects,
)
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind
from apps.editing.domain.value_objects.upload_parts import MAX_PARTS, UploadPart, plan_upload_parts
from tests.pure.editing.fakes import (
    OWNER,
    SETTINGS,
    FakeMultipartStorage,
    FixedClock,
    InMemoryJobRepository,
    InMemoryProjectRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def test_plan_splits_into_equal_parts_with_smaller_last():
    assert plan_upload_parts(1000, 300) == (
        UploadPart(1, 300), UploadPart(2, 300), UploadPart(3, 300), UploadPart(4, 100))
    assert plan_upload_parts(600, 300) == (UploadPart(1, 300), UploadPart(2, 300))
    assert plan_upload_parts(10, 300) == (UploadPart(1, 10),)


def test_plan_grows_part_size_to_stay_within_part_limit():
    parts = plan_upload_parts(MAX_PARTS * 10 + 1, 5)
    assert len(parts) <= MAX_PARTS
    assert {p.size for p in parts[:-1]} == {11}
    assert sum(p.size for p in parts) == MAX_PARTS * 10 + 1


def test_plan_rejects_non_positive_sizes():
    with pytest.raises(InvalidUpload):
        plan_upload_parts(0, 300)
    with pytest.raises(InvalidUpload):
        plan_upload_parts(100, 0)


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeMultipartStorage()
        self.clock = FixedClock(T0)

    def create(self, size: int = 1000, owner=OWNER):
        service = CreateProjectService(self.projects, self.storage, self.clock, SETTINGS)
        cmd = CreateProjectCommand(owner_id=owner, filename="a.mp4", content_type="video/mp4", size_bytes=size)
        return service.execute(cmd).project.id

    def start(self, project_id, owner=OWNER):
        return StartMultipartUploadService(self.projects, self.storage, SETTINGS).execute(project_id, owner)

    def sign(self, project_id, upload_id, numbers, owner=OWNER):
        return SignUploadPartsService(self.projects, self.storage, SETTINGS).execute(
            project_id, owner, upload_id, numbers)

    def complete(self, project_id, upload_id, numbers, owner=OWNER):
        complete_upload = CompleteUploadService(self.projects, self.jobs, self.storage, self.clock, SETTINGS)
        cmd = CompleteMultipartUploadCommand(
            project_id=project_id, owner_id=owner, upload_id=upload_id,
            parts=[UploadedPart(part_number=n, etag=f'"e{n}"') for n in numbers])
        return CompleteMultipartUploadService(self.projects, self.storage, complete_upload, SETTINGS).execute(cmd)

    def abort(self, project_id, upload_id, owner=OWNER):
        AbortMultipartUploadService(self.projects, self.storage).execute(project_id, owner, upload_id)


@pytest.fixture
def env() -> Env:
    return Env()


def test_start_issues_part_urls_bound_to_part_lengths(env):
    pid = env.create(1000)
    key = env.projects.get(pid).source_key
    started = env.start(pid)
    assert started.part_size == 300
    assert [(p.part_number, p.size) for p in started.parts] == [(1, 300), (2, 300), (3, 300), (4, 100)]
    assert started.parts[0].upload_url == f"https://fake/part/{key}?upload={started.upload_id}&part=1"
    assert env.storage.uploads[started.upload_id] == (key, "video/mp4")
    assert env.storage.part_lengths[(started.upload_id, 4)] == 100
    assert env.storage.part_expires[(started.upload_id, 1)] == SETTINGS.upload_presign_expires_seconds


def test_sign_reissues_urls_for_requested_parts(env):
    pid = env.create(1000)
    started = env.start(pid)
    again = env.sign(pid, started.upload_id, [4, 2])
    assert [(p.part_number, p.size) for p in again] == [(4, 100), (2, 300)]
    with pytest.raises(InvalidUpload):
        env.sign(pid, started.upload_id, [5])
    with pytest.raises(InvalidUpload):
        env.sign(pid, started.upload_id, [0])


def test_complete_finishes_storage_upload_then_starts_preprocessing(env):
    pid = env.create(1000)
    started = env.start(pid)
    dto = env.complete(pid, started.upload_id, [1, 2, 3, 4])
    key = env.projects.get(pid).source_key
    assert env.storage.completed == [(key, started.upload_id, [(1, '"e1"'), (2, '"e2"'), (3, '"e3"'), (4, '"e4"')])]
    assert dto.status == "preprocessing"
    assert [j.kind for j in env.jobs.for_project(pid)] == [JobKind.PREPROCESS]


def test_complete_rejects_missing_or_unordered_parts(env):
    pid = env.create(1000)
    started = env.start(pid)
    for numbers in ([1, 2, 3], [1, 2, 4, 3], [1, 2, 3, 4, 5], [1, 1, 2, 3]):
        with pytest.raises(InvalidUpload):
            env.complete(pid, started.upload_id, numbers)
    assert env.storage.completed == []


def test_complete_again_after_success_returns_current_project(env):
    pid = env.create(1000)
    started = env.start(pid)
    env.complete(pid, started.upload_id, [1, 2, 3, 4])
    again = env.complete(pid, started.upload_id, [1, 2, 3, 4])
    assert again.status == "preprocessing"
    assert len(env.storage.completed) == 1 and len(env.jobs.for_project(pid)) == 1


def test_complete_can_be_retried_after_limit_error(env):
    """저장소에서는 합쳤지만 진행 중 한도로 실패했다. 다시 부르면 이미 합친 객체로 이어 간다."""
    pid = env.create(1000)
    started = env.start(pid)
    others = []
    for _ in range(SETTINGS.max_active_projects_per_user):
        other = env.create(1000)
        env.complete(other, env.start(other).upload_id, [1, 2, 3, 4])
        others.append(other)
    with pytest.raises(TooManyActiveProjects):
        env.complete(pid, started.upload_id, [1, 2, 3, 4])
    env.projects.get(others[0]).fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)
    assert env.complete(pid, started.upload_id, [1, 2, 3, 4]).status == "preprocessing"


def test_abort_cancels_storage_upload(env):
    pid = env.create(1000)
    started = env.start(pid)
    env.abort(pid, started.upload_id)
    assert env.storage.aborted == [(env.projects.get(pid).source_key, started.upload_id)]


def test_multipart_requires_owned_video_project_awaiting_upload(env):
    pid = env.create(1000)
    other = uuid4()
    with pytest.raises(ProjectNotFound):
        env.start(pid, owner=other)
    upload_id = env.start(pid).upload_id
    with pytest.raises(ProjectNotFound):
        env.sign(pid, upload_id, [1], owner=other)
    with pytest.raises(ProjectNotFound):
        env.complete(pid, upload_id, [1, 2, 3, 4], owner=other)
    with pytest.raises(ProjectNotFound):
        env.abort(pid, upload_id, owner=other)

    env.complete(pid, upload_id, [1, 2, 3, 4])
    with pytest.raises(InvalidStateTransition):
        env.start(pid)
    with pytest.raises(InvalidStateTransition):
        env.sign(pid, upload_id, [1])

    photo = CreatePhotoProjectService(env.projects, env.storage, env.clock, SETTINGS).execute(
        CreatePhotoProjectCommand(owner_id=OWNER, prompt="p",
                                  photos=[PhotoInput(filename="a.jpg", content_type="image/jpeg", size_bytes=10)]))
    with pytest.raises(InvalidStateTransition):
        env.start(photo.project.id)
