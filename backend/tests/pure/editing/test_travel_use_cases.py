"""여행일지(사진만) 프로젝트 유스케이스 테스트. 사진 홍보 영상(compose → promo_render) 흐름을 다시 쓴다."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from apps.editing.app.dtos.job_dtos import ClaimJobCommand, CompleteJobCommand, FailJobCommand
from apps.editing.app.dtos.project_dtos import CreateTravelProjectCommand, EditHookTitleCommand, PhotoInput
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    CreateTravelProjectService,
    EditHookTitleService,
    IssueUploadUrlService,
    RetryProjectService,
)
from apps.editing.app.use_cases.worker_use_cases import ClaimJobService, CompleteJobService, FailJobService
from apps.editing.domain.errors import (
    DailyProjectLimitReached,
    InvalidJobResult,
    InvalidStateTransition,
    InvalidUpload,
    ProjectNotFound,
    TooManyActiveProjects,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.statuses import JobKind, ProjectKind, ProjectStatus
from tests.pure.editing.fakes import (
    OWNER,
    SETTINGS,
    FakeObjectStorage,
    FixedClock,
    InMemoryJobRepository,
    InMemoryProjectRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
MEMO = "친구들과 부산 2박 3일"


def photos(n: int, content_type: str = "image/jpeg") -> list[tuple[str, str, int]]:
    return [(f"p{i}.jpg", content_type, 10 + i) for i in range(1, n + 1)]


def storyboard(n: int, seconds: float = 4.0) -> dict:
    return {
        "hook_title": "부산, 사흘의 기록",
        "scenes": [{"photo": i, "motion": "zoom_in", "caption": "바다 앞에서", "caption_at": "bottom",
                    "seconds": seconds} for i in range(1, n + 1)],
        "end_card": {"title": "부산 여행", "cta": ""},
        "music": "calm",
    }


def clean(n: int) -> list[str]:
    return [f"clean/{i}.jpg" for i in range(1, n + 1)]


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def create(self, items=None, prompt: str = MEMO, **flags):
        items = photos(3) if items is None else items
        cmd = CreateTravelProjectCommand(
            owner_id=OWNER, prompt=prompt,
            photos=[PhotoInput(filename=f, content_type=t, size_bytes=s) for f, t, s in items], **flags,
        )
        return CreateTravelProjectService(self.projects, self.storage, self.clock, SETTINGS).execute(cmd)

    def put(self, project_id, name, size=1):
        self.storage.sizes[f"projects/{project_id}/artifacts/{name}"] = size

    def uploaded(self, n: int = 3, **flags):
        """사진을 모두 올리고 compose 작업이 대기 중인 여행일지 프로젝트."""
        items = photos(n)
        created = self.create(items, **flags)
        pid = created.project.id
        for upload, (_, _, size) in zip(created.uploads, items):
            self.put(pid, upload.name, size)
        CompleteUploadService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(pid, OWNER)
        return self.projects.get(pid)

    def claim(self):
        return ClaimJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(
            ClaimJobCommand(worker_id="w1"))

    def complete(self, job_id, result):
        CompleteJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(
            CompleteJobCommand(job_id=job_id, worker_id="w1", result=result))

    def composed(self, n: int = 3):
        """compose까지 마쳐 promo_render가 대기 중인 프로젝트."""
        project = self.uploaded(n)
        for name in clean(n):
            self.put(project.id, name)
        self.complete(self.claim().job_id, {"storyboard": storyboard(n)})
        return project

    def done(self, n: int = 3):
        project = self.composed(n)
        render = self.claim()
        self.put(project.id, "shorts/promo-1.mp4")
        self.complete(render.job_id, {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}]})
        return project


@pytest.fixture
def env() -> Env:
    return Env()


def test_create_travel_validation(env):
    created = env.create()
    assert created.project.kind == "travel" and created.project.prompt == MEMO
    assert created.project.show_place is True and created.project.blur_enabled is True  # 기본값
    assert [u.name for u in created.uploads] == ["inputs/1.jpg", "inputs/2.jpg", "inputs/3.jpg"]
    assert len(env.create(photos(20)).uploads) == 20
    off = env.create(show_place=False, blur_enabled=False).project
    assert off.show_place is False and off.blur_enabled is False

    before = dict(env.projects.items)
    for bad in (dict(items=photos(2)), dict(items=photos(21)), dict(items=photos(3, "image/heic")),
                dict(prompt=""), dict(prompt=" \n "), dict(prompt="가" * 501),
                dict(items=[("p.jpg", "image/jpeg", SETTINGS.max_photo_bytes + 1)] * 3)):
        with pytest.raises(InvalidUpload):
            env.create(**bad)
    assert env.projects.items == before


def test_travel_compose_payload_has_mode_and_flags(env):
    project = env.uploaded(3, show_place=False, blur_enabled=True)
    assert project.status == ProjectStatus.PLANNING and project.kind == ProjectKind.TRAVEL
    [job] = env.jobs.for_project(project.id)
    assert job.kind == JobKind.COMPOSE
    assert job.payload == {"prompt": MEMO, "photos": ["inputs/1.jpg", "inputs/2.jpg", "inputs/3.jpg"],
                           "mode": "travel", "travel": {"show_place": False, "blur": True}}


def test_compose_travel_requires_clean_photos(env):
    """흐림을 거친 clean 사진이 모두 있어야 받는다. 옛 작업자가 흐림 없이 처리한 결과를 막는다."""
    project = env.uploaded(3)
    job = env.claim()
    with pytest.raises(InvalidJobResult, match="clean/1.jpg"):
        env.complete(job.job_id, {"storyboard": storyboard(3)})
    env.put(project.id, "clean/1.jpg")
    env.put(project.id, "clean/2.jpg")
    with pytest.raises(InvalidJobResult, match="clean/3.jpg"):
        env.complete(job.job_id, {"storyboard": storyboard(3)})
    assert project.status == ProjectStatus.PLANNING and project.shorts == ()
    env.put(project.id, "clean/3.jpg")
    env.complete(job.job_id, {"storyboard": storyboard(3)})
    assert project.status == ProjectStatus.RENDERING


def test_travel_promo_payload_uses_clean(env):
    project = env.composed(3)
    render = env.jobs.for_project(project.id)[-1]
    assert render.kind == JobKind.PROMO_RENDER
    assert render.payload["photos"] == clean(3) and render.payload["voice"] is False
    assert render.payload["storyboard"]["hook_title"] == "부산, 사흘의 기록"


def test_travel_rerender_keeps_clean_photos_and_no_voice(env):
    project = env.done(3)
    cmd = EditHookTitleCommand(project_id=project.id, owner_id=OWNER, short_id="promo-1", hook_title="새 제목")
    EditHookTitleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(cmd)
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.PROMO_RENDER and job.payload["storyboard"]["hook_title"] == "새 제목"
    assert job.payload["photos"] == clean(3) and job.payload["voice"] is False


def test_travel_promo_render_retry_keeps_clean_photos(env):
    project = env.composed(3)
    render = env.claim()
    FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(
        FailJobCommand(job_id=render.job_id, worker_id="w1", error="boom", retryable=False))
    RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.PROMO_RENDER and job.id != render.job_id
    assert job.payload["photos"] == clean(3) and job.payload["voice"] is False


def test_travel_storyboard_allows_up_to_20_scenes_and_60_seconds(env):
    project = env.uploaded(20)
    for name in clean(20):
        env.put(project.id, name)
    job = env.claim()
    with pytest.raises(InvalidJobResult):  # 20 × 3 + 1.5 + 2.5 = 64초
        env.complete(job.job_id, {"storyboard": storyboard(20, seconds=3.0)})
    too_many = storyboard(20, seconds=2.0)
    too_many["scenes"].append({**too_many["scenes"][0]})
    with pytest.raises(InvalidJobResult):  # 장면 21개
        env.complete(job.job_id, {"storyboard": too_many})
    env.complete(job.job_id, {"storyboard": storyboard(20, seconds=2.5)})  # 54초
    assert project.status == ProjectStatus.RENDERING and project.shorts[0].end == 54.0


def test_travel_storyboard_longer_than_promo_limit(env):
    """사진 홍보(15~30초)보다 긴 영상도 받는다."""
    project = env.uploaded(5)
    for name in clean(5):
        env.put(project.id, name)
    env.complete(env.claim().job_id, {"storyboard": storyboard(5, seconds=8.0)})  # 44초
    assert project.shorts[0].end == 44.0


def test_travel_project_does_not_issue_video_upload_url(env):
    pid = env.create().project.id
    with pytest.raises(InvalidStateTransition):
        IssueUploadUrlService(env.projects, env.storage, SETTINGS).execute(pid, OWNER)


def test_travel_creation_counts_toward_user_limits(env):
    """여행일지도 사용자 진행 중 한도와 24시간 생성 한도를 따른다."""
    for _ in range(SETTINGS.max_active_projects_per_user):
        env.uploaded()  # planning(compose 대기)은 진행 중이다
    with pytest.raises(TooManyActiveProjects):
        env.create()
    assert env.projects.locked_owners[-1] == OWNER  # 한도를 세기 전에 사용자를 잠근다


def test_travel_creation_daily_limit(env):
    for _ in range(SETTINGS.max_daily_projects_per_user):
        env.create()
        env.clock.advance(60)
    with pytest.raises(DailyProjectLimitReached):
        env.create()


def test_travel_project_of_other_user_is_not_found(env):
    pid = env.create().project.id
    other = uuid4()
    with pytest.raises(ProjectNotFound):
        CompleteUploadService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(pid, other)
    project = env.done(3)
    cmd = EditHookTitleCommand(project_id=project.id, owner_id=other, short_id="promo-1", hook_title="남의 제목")
    with pytest.raises(ProjectNotFound):
        EditHookTitleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(cmd)
    with pytest.raises(ProjectNotFound):
        RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, other)
    assert env.jobs.for_project(project.id)[-1].kind == JobKind.PROMO_RENDER  # 새 작업이 없다
    assert len(env.jobs.for_project(project.id)) == 2


def test_travel_upload_complete_needs_every_photo(env):
    created = env.create()
    pid = created.project.id
    env.put(pid, "inputs/1.jpg", 11)
    env.put(pid, "inputs/2.jpg", 12)
    env.put(pid, "inputs/3.jpg", 99)  # 선언한 크기(13)와 다르다
    with pytest.raises(UploadIncomplete):
        CompleteUploadService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(pid, OWNER)
    assert env.projects.get(pid).status == ProjectStatus.AWAITING_UPLOAD and env.jobs.for_project(pid) == []
