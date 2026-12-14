"""사진 프로젝트(홍보 영상) 유스케이스 테스트."""

from datetime import UTC, datetime

import pytest

from apps.editing.app.dtos.job_dtos import ClaimJobCommand, CompleteJobCommand, FailJobCommand
from apps.editing.app.dtos.project_dtos import CreatePhotoProjectCommand, EditHookTitleCommand, PhotoInput
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    CreatePhotoProjectService,
    EditHookTitleService,
    GetProjectService,
    IssueUploadUrlService,
    RetryProjectService,
)
from apps.editing.app.use_cases.worker_use_cases import ClaimJobService, CompleteJobService, FailJobService
from apps.editing.domain.errors import (
    InvalidJobResult,
    InvalidStateTransition,
    InvalidUpload,
    RetryLimitExceeded,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind, ProjectStatus, SubtitleStyle
from tests.pure.editing.fakes import (
    OWNER,
    SETTINGS,
    FakeObjectStorage,
    FixedClock,
    InMemoryJobRepository,
    InMemoryProjectRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
PROMPT = "성수동 카페 소소의 말차 라떼"


def storyboard(photos=(1, 2, 3), seconds=4.0) -> dict:
    return {
        "hook_title": "말차 라떼, 오늘부터",
        "scenes": [{"photo": n, "motion": "zoom_in", "caption": "직접 갈아", "caption_at": "bottom",
                    "seconds": seconds} for n in photos],
        "end_card": {"title": "카페 소소", "cta": "지금 확인해 보세요"},
        "music": "bright",
    }


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def create(self, photos=(("a.jpg", "image/jpeg", 10), ("b.png", "image/png", 20))):
        cmd = CreatePhotoProjectCommand(
            owner_id=OWNER, prompt=PROMPT,
            photos=[PhotoInput(filename=f, content_type=t, size_bytes=s) for f, t, s in photos],
        )
        return CreatePhotoProjectService(self.projects, self.storage, self.clock, SETTINGS).execute(cmd)

    def put(self, project_id, name, size):
        self.storage.sizes[f"projects/{project_id}/artifacts/{name}"] = size

    def complete_upload(self, project_id):
        return CompleteUploadService(self.projects, self.jobs, self.storage, self.clock,
                                     SETTINGS).execute(project_id, OWNER)

    def uploaded(self, photos=(("a.jpg", "image/jpeg", 10), ("b.png", "image/png", 20))):
        """사진을 모두 올리고 compose 작업이 대기 중인 프로젝트."""
        created = self.create(photos)
        pid = created.project.id
        for upload, (_, _, size) in zip(created.uploads, photos):
            self.put(pid, upload.name, size)
        self.complete_upload(pid)
        return self.projects.get(pid)

    def claim(self):
        return ClaimJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(
            ClaimJobCommand(worker_id="w1"))

    def complete(self, job_id, result):
        CompleteJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(
            CompleteJobCommand(job_id=job_id, worker_id="w1", result=result))

    def done(self):
        """사진 3장으로 compose·promo_render를 마친 프로젝트."""
        project = self.uploaded(THREE)
        self.complete(self.claim().job_id, {"storyboard": storyboard()})
        render = self.claim()
        self.put(project.id, "shorts/promo-1.mp4", 1)
        self.complete(render.job_id, {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}]})
        return project


THREE = (("a.jpg", "image/jpeg", 10), ("b.png", "image/png", 20), ("c.webp", "image/webp", 30))


@pytest.fixture
def env() -> Env:
    return Env()


def test_만들면_사진마다_업로드_URL을_준다(env):
    created = env.create()
    pid = created.project.id
    assert created.project.kind == "photo" and created.project.prompt == PROMPT
    assert created.project.status == "awaiting_upload" and created.project.source_url is None
    assert [u.name for u in created.uploads] == ["inputs/1.jpg", "inputs/2.png"]
    assert created.uploads[0].upload_url == f"https://fake/put/projects/{pid}/artifacts/inputs/1.jpg"
    assert created.uploads[1].upload_headers == {"Content-Type": "image/png"}
    key = f"projects/{pid}/artifacts/inputs/2.png"
    assert env.storage.put_content_types[key] == "image/png" and env.storage.put_content_lengths[key] == 20
    assert env.storage.put_expires[key] == 1800  # 사용자 업로드 URL 만료


def test_잘못된_사진은_거부한다(env):
    with pytest.raises(InvalidUpload):
        env.create(photos=(("a.heic", "image/heic", 10),))
    assert env.projects.items == {}


def test_사진이_하나라도_없으면_올리기_완료를_거부하고_작업을_만들지_않는다(env):
    pid = env.create().project.id
    env.put(pid, "inputs/1.jpg", 10)
    with pytest.raises(UploadIncomplete):
        env.complete_upload(pid)
    assert env.jobs.for_project(pid) == []
    assert env.projects.get(pid).status == ProjectStatus.AWAITING_UPLOAD


def test_사진이_모두_있으면_compose_작업을_만든다(env):
    project = env.uploaded()
    assert project.status == ProjectStatus.PLANNING
    [job] = env.jobs.for_project(project.id)
    assert job.kind == JobKind.COMPOSE
    assert job.payload == {"prompt": PROMPT, "photos": ["inputs/1.jpg", "inputs/2.png"]}


def test_올리기_완료_재전송은_작업을_더_만들지_않는다(env):
    project = env.uploaded()
    env.complete_upload(project.id)
    assert len(env.jobs.for_project(project.id)) == 1


def test_없는_사진을_쓰는_구성표는_잘못된_결과다(env):
    project = env.uploaded(THREE)
    job = env.claim()
    with pytest.raises(InvalidJobResult):
        env.complete(job.job_id, {"storyboard": storyboard(photos=(1, 2, 3, 4))})
    assert project.status == ProjectStatus.PLANNING and project.shorts == ()


def test_형식이_틀린_구성표는_잘못된_결과다(env):
    env.uploaded(THREE)
    job = env.claim()
    with pytest.raises(InvalidJobResult):
        env.complete(job.job_id, {"storyboard": {**storyboard(), "music": "jazz"}})


def test_구성표를_숏폼_하나로_저장하고_promo_render를_만든다(env):
    project = env.uploaded(THREE)
    env.complete(env.claim().job_id, {"storyboard": storyboard()})
    assert project.status == ProjectStatus.RENDERING
    [short] = project.shorts
    assert (short.short_id, short.index, short.style, short.start) == ("promo-1", 0, SubtitleStyle.HIGHLIGHT, 0)
    assert short.end == 4.0 * 3 + 1.5 + 2.5 and short.title == "말차 라떼, 오늘부터"
    assert short.edl["hook_title"] == "말차 라떼, 오늘부터"
    render = env.jobs.for_project(project.id)[-1]
    assert render.kind == JobKind.PROMO_RENDER
    saved = storyboard()
    saved["end_card"]["seconds"] = 2.5  # 생략한 끝 카드 길이는 기본값으로 채워 저장한다
    assert render.payload == {"storyboard": saved,
                              "photos": ["inputs/1.jpg", "inputs/2.png", "inputs/3.webp"]}


def test_promo_render_결과로_완료된다(env):
    project = env.done()
    assert project.status == ProjectStatus.DONE
    assert project.shorts[0].output_name == "shorts/promo-1.mp4"


def test_promo_render_결과의_duration이_숏폼_end에_반영된다(env):
    project = env.uploaded(THREE)
    env.complete(env.claim().job_id, {"storyboard": storyboard()})
    render = env.claim()
    env.put(project.id, "shorts/promo-1.mp4", 1)
    env.complete(render.job_id, {"outputs": [
        {"short_id": "promo-1", "output_name": "shorts/promo-1.mp4", "duration": 18.4}]})
    assert project.status == ProjectStatus.DONE
    assert project.shorts[0].end == 18.4


def test_훅_제목을_고치면_promo_render를_다시_만든다(env):
    project = env.done()
    cmd = EditHookTitleCommand(project_id=project.id, owner_id=OWNER, short_id="promo-1", hook_title="새 제목")
    EditHookTitleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(cmd)
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.PROMO_RENDER
    assert job.payload["storyboard"]["hook_title"] == "새 제목"
    assert job.payload["photos"] == ["inputs/1.jpg", "inputs/2.png", "inputs/3.webp"]


def test_compose_실패_뒤_재시도는_같은_payload로_compose를_만든다(env):
    project = env.uploaded()
    job = env.claim()
    FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(
        FailJobCommand(job_id=job.job_id, worker_id="w1", error="boom", retryable=False))
    assert project.status == ProjectStatus.FAILED

    dto = RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
    assert dto.status == "planning"
    new = env.jobs.for_project(project.id)[-1]
    assert new.kind == JobKind.COMPOSE and new.id != job.job_id
    assert new.payload == {"prompt": PROMPT, "photos": ["inputs/1.jpg", "inputs/2.png"]}


def test_사진_프로젝트는_영상_업로드_URL을_다시_받지_않는다(env):
    pid = env.create().project.id
    with pytest.raises(InvalidStateTransition):
        IssueUploadUrlService(env.projects, env.storage, SETTINGS).execute(pid, OWNER)


def test_조회는_사진_프로젝트에_원본_URL을_주지_않는다(env):
    project = env.uploaded()
    dto = GetProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
    assert dto.kind == "photo" and dto.source_url is None


def test_재시도_한도를_넘으면_사진을_다시_올리라고_안내한다(env):
    project = env.uploaded()
    service = RetryProjectService(env.projects, env.jobs, env.storage, env.clock,
                                  SETTINGS.model_copy(update={"max_project_retries": 0}))
    project.fail(FailureCode.JOB_FAILED, JobKind.COMPOSE, env.clock.now())
    with pytest.raises(RetryLimitExceeded, match="사진을 다시 올려 주세요"):
        service.execute(project.id, OWNER)
