"""영상 여행일지·브이로그(클립이 섞인 입력) 유스케이스 테스트. diary_compose → diary_render 흐름."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from apps.editing.app.dtos.job_dtos import ClaimJobCommand, CompleteJobCommand, FailJobCommand
from apps.editing.app.dtos.project_dtos import (
    CreateDiaryProjectCommand,
    EditHookTitleCommand,
    EditSubtitleStyleCommand,
    IssueInputUploadUrlsCommand,
    PhotoInput,
)
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    CreateDiaryProjectService,
    EditHookTitleService,
    EditSubtitleStyleService,
    IssueInputUploadUrlsService,
    IssueUploadUrlService,
    RetryProjectService,
)
from apps.editing.app.use_cases.worker_use_cases import ClaimJobService, CompleteJobService, FailJobService
from apps.editing.domain.errors import (
    InvalidJobResult,
    InvalidStateTransition,
    InvalidUpload,
    InvalidValue,
    ProjectNotFound,
    RetryLimitExceeded,
    TooManyActiveProjects,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.statuses import (
    FailureCode,
    JobKind,
    ProjectKind,
    ProjectStatus,
    SubtitleStyle,
)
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
GIB = 1024 ** 3


def clip(n: int, size: int = 100, content_type: str = "video/mp4") -> tuple[str, str, int]:
    return (f"c{n}.mp4", content_type, size)


def photo(n: int, size: int = 10) -> tuple[str, str, int]:
    return (f"p{n}.jpg", "image/jpeg", size)


MIXED = [clip(1), photo(2), clip(3, content_type="video/quicktime")]


def scene(item: int, start: float = 0.0, end: float = 5.0, **extra) -> dict:
    return {"item": item, "start": start, "end": end, "caption": "바다 앞에서", "caption_at": "bottom",
            "sound": "original", "motion": None, **extra}


def storyboard(items=(1, 2, 3), seconds: float = 5.0) -> dict:
    return {
        "hook_title": "부산, 사흘의 기록",
        "scenes": [scene(i, 0.0, seconds) for i in items],
        "end_card": {"title": "부산 여행", "cta": ""},
        "music": "calm",
    }


def scenes(n: int) -> list[str]:
    return [f"clean/scenes/{k}.mp4" for k in range(1, n + 1)]


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def create(self, items=None, style: str = "travel", prompt: str = MEMO, owner=OWNER, settings=SETTINGS,
               **flags):
        items = MIXED if items is None else items
        cmd = CreateDiaryProjectCommand(
            owner_id=owner, style=style, prompt=prompt,
            items=[PhotoInput(filename=f, content_type=t, size_bytes=s) for f, t, s in items], **flags,
        )
        return CreateDiaryProjectService(self.projects, self.storage, self.clock, settings).execute(cmd)

    def put(self, project_id, name, size=1):
        self.storage.sizes[f"projects/{project_id}/artifacts/{name}"] = size

    def uploaded(self, items=None, **kw):
        """입력을 모두 올리고 diary_compose 작업이 대기 중인 프로젝트."""
        items = MIXED if items is None else items
        created = self.create(items, **kw)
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

    def put_compose_outputs(self, project_id, n: int = 3):
        self.put(project_id, "diary/meta.json")
        for name in scenes(n):
            self.put(project_id, name)

    def composed(self, **kw):
        """diary_compose까지 마쳐 diary_render가 대기 중인 프로젝트."""
        project = self.uploaded(**kw)
        self.put_compose_outputs(project.id)
        self.complete(self.claim().job_id, {"storyboard": storyboard()})
        return project

    def done(self, **kw):
        project = self.composed(**kw)
        render = self.claim()
        self.put(project.id, "shorts/diary-1.mp4")
        self.complete(render.job_id, {"outputs": [
            {"short_id": "diary-1", "output_name": "shorts/diary-1.mp4", "duration": 17.5}]})
        return project


@pytest.fixture
def env() -> Env:
    return Env()


# 만들기

def test_create_diary_names_inputs_by_kind(env):
    created = env.create()
    assert created.project.kind == "travel_video" and created.project.prompt == MEMO
    assert created.project.show_place is True and created.project.blur_enabled is True  # travel 기본값
    assert [u.name for u in created.uploads] == ["inputs/1.mp4", "inputs/2.jpg", "inputs/3.mov"]
    assert [u.upload_headers for u in created.uploads] == [
        {"Content-Type": "video/mp4"}, {"Content-Type": "image/jpeg"}, {"Content-Type": "video/quicktime"}]
    key = f"projects/{created.project.id}/artifacts/inputs/1.mp4"
    assert env.storage.put_content_lengths[key] == 100 and env.storage.put_content_types[key] == "video/mp4"


def test_create_vlog_defaults_and_empty_memo(env):
    vlog = env.create(style="vlog", prompt="").project
    assert vlog.kind == "vlog" and vlog.prompt == ""
    assert vlog.show_place is False and vlog.blur_enabled is True  # vlog는 위치 기본 끔
    assert env.create(style="vlog", show_place=True).project.show_place is True
    off = env.create(show_place=False, blur_enabled=False).project
    assert off.show_place is False and off.blur_enabled is False
    assert len(env.create([clip(1)] * 20).uploads) == 20
    assert env.create([clip(1), clip(2), clip(3)]).project.kind == "travel_video"  # 클립만도 된다


def test_create_diary_validation(env):
    settings = SETTINGS.model_copy(update={"max_clip_bytes": 2 * GIB, "max_diary_total_bytes": 4 * GIB})
    before = dict(env.projects.items)
    for bad in (
        dict(items=[clip(1), photo(2)]),  # 2개
        dict(items=[clip(1)] * 21),  # 21개
        dict(items=[photo(1), photo(2), photo(3)]),  # 클립 없음(사진만은 /travel)
        dict(items=[clip(1), photo(2), ("p.heic", "image/heic", 10)]),  # HEIC
        dict(items=[clip(1), photo(2), ("a.avi", "video/x-msvideo", 10)]),  # 클립 형식
        dict(items=[clip(1), photo(2), ("", "image/jpeg", 10)]),  # 파일 이름
        dict(items=[clip(1), photo(2), photo(3, SETTINGS.max_photo_bytes + 1)]),  # 사진 크기
        dict(items=[clip(1, 2 * GIB + 1), photo(2), photo(3)]),  # 클립 크기
        dict(items=[clip(1, 2 * GIB), clip(2, 2 * GIB), photo(3)]),  # 합계 4GiB 초과
        dict(items=[clip(1, 0), photo(2), photo(3)]),  # 0바이트
        dict(prompt=""),  # 여행일지 메모 필수
        dict(prompt="   "),  # 공백만 있는 메모도 빈 메모다
        dict(prompt="가" * 501),
        dict(style="vlog", prompt="가" * 501),
        dict(style="cooking"),
    ):
        with pytest.raises(InvalidUpload):
            env.create(**{"settings": settings, **bad})
    assert env.projects.items == before
    env.create([clip(1, 2 * GIB), clip(2, 2 * GIB - 20), photo(3)], settings=settings)  # 합계 4GiB 이하


def test_settings_have_clip_limits():
    assert SETTINGS.max_clip_bytes == 2 * GIB and SETTINGS.max_diary_total_bytes == 4 * GIB


def test_create_diary_counts_toward_limits(env):
    for _ in range(SETTINGS.max_active_projects_per_user):
        env.uploaded()
    with pytest.raises(TooManyActiveProjects):
        env.create()
    assert env.projects.locked_owners[-1] == OWNER


# 업로드 완료·compose payload

def test_diary_compose_payload(env):
    project = env.uploaded(style="vlog", prompt="", blur_enabled=False)
    assert project.status == ProjectStatus.PLANNING and project.kind == ProjectKind.VLOG
    [job] = env.jobs.for_project(project.id)
    assert job.kind == JobKind.DIARY_COMPOSE
    assert job.payload == {
        "style": "vlog", "prompt": "",
        "items": [{"name": "inputs/1.mp4", "kind": "clip"}, {"name": "inputs/2.jpg", "kind": "photo"},
                  {"name": "inputs/3.mov", "kind": "clip"}],
        "show_place": False, "blur": False,
    }


def test_complete_upload_checks_each_input_size(env):
    created = env.create()
    pid = created.project.id
    env.put(pid, "inputs/1.mp4", 100)
    env.put(pid, "inputs/2.jpg", 10)  # inputs/3.mov 없음
    with pytest.raises(UploadIncomplete):
        CompleteUploadService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(pid, OWNER)
    assert env.projects.get(pid).status == ProjectStatus.AWAITING_UPLOAD and env.jobs.for_project(pid) == []


# 입력 업로드 URL 다시 받기

def test_issue_input_upload_urls(env):
    pid = env.create().project.id
    service = IssueInputUploadUrlsService(env.projects, env.storage, SETTINGS)
    got = service.execute(IssueInputUploadUrlsCommand(project_id=pid, owner_id=OWNER,
                                                      names=["inputs/3.mov", "inputs/1.mp4"]))
    assert [u.name for u in got.uploads] == ["inputs/3.mov", "inputs/1.mp4"]
    assert got.uploads[0].upload_headers == {"Content-Type": "video/quicktime"}
    assert env.storage.put_content_lengths[f"projects/{pid}/artifacts/inputs/3.mov"] == 100
    for names in (["inputs/9.mp4"], ["source"], ["inputs/1.mp4", "inputs/1.mp4"]):
        with pytest.raises(InvalidValue):
            service.execute(IssueInputUploadUrlsCommand(project_id=pid, owner_id=OWNER, names=names))
    with pytest.raises(ProjectNotFound):  # 남의 프로젝트
        service.execute(IssueInputUploadUrlsCommand(project_id=pid, owner_id=uuid4(), names=["inputs/1.mp4"]))


def test_issue_input_upload_urls_state_and_kind(env):
    service = IssueInputUploadUrlsService(env.projects, env.storage, SETTINGS)
    uploaded = env.uploaded()
    with pytest.raises(InvalidStateTransition):  # 업로드를 마친 뒤
        service.execute(IssueInputUploadUrlsCommand(project_id=uploaded.id, owner_id=OWNER, names=["inputs/1.mp4"]))
    from tests.pure.editing.test_travel_use_cases import Env as TravelEnv

    travel = TravelEnv()
    travel.projects, travel.storage = env.projects, env.storage
    pid = travel.create().project.id  # 사진만 여행일지도 된다
    got = service.execute(IssueInputUploadUrlsCommand(project_id=pid, owner_id=OWNER, names=["inputs/2.jpg"]))
    assert [u.name for u in got.uploads] == ["inputs/2.jpg"]


def test_issue_input_upload_urls_rejects_video_project(env):
    from apps.editing.app.dtos.project_dtos import CreateProjectCommand
    from apps.editing.app.use_cases.project_use_cases import CreateProjectService

    video = CreateProjectService(env.projects, env.storage, env.clock, SETTINGS).execute(
        CreateProjectCommand(owner_id=OWNER, filename="a.mp4", content_type="video/mp4", size_bytes=1))
    with pytest.raises(InvalidStateTransition):
        IssueInputUploadUrlsService(env.projects, env.storage, SETTINGS).execute(
            IssueInputUploadUrlsCommand(project_id=video.project.id, owner_id=OWNER, names=["source"]))


def test_diary_project_does_not_issue_video_upload_url(env):
    pid = env.create().project.id
    with pytest.raises(InvalidStateTransition):
        IssueUploadUrlService(env.projects, env.storage, SETTINGS).execute(pid, OWNER)


# diary_compose 결과

def test_diary_compose_creates_short_and_render_job(env):
    project = env.composed()
    assert project.status == ProjectStatus.RENDERING
    [short] = project.shorts
    assert short.short_id == "diary-1" and short.title == "부산, 사흘의 기록"
    assert short.end == 17.5  # 장면 5초 × 3 + 끝 카드 2.5초
    render = env.jobs.for_project(project.id)[-1]
    assert render.kind == JobKind.DIARY_RENDER
    assert render.payload == {"storyboard": short.edl, "scenes": scenes(3)}
    assert render.payload["storyboard"]["scenes"][0]["sound"] == "original"


@pytest.mark.parametrize("missing", ["diary/meta.json", "clean/scenes/2.mp4", "clean/scenes/3.mp4"])
def test_diary_compose_requires_meta_and_clean_scenes(env, missing):
    project = env.uploaded()
    env.put_compose_outputs(project.id)
    del env.storage.sizes[f"projects/{project.id}/artifacts/{missing}"]
    job = env.claim()
    with pytest.raises(InvalidJobResult, match=missing):
        env.complete(job.job_id, {"storyboard": storyboard()})
    assert project.status == ProjectStatus.PLANNING and project.shorts == ()
    env.put(project.id, missing)
    env.complete(job.job_id, {"storyboard": storyboard()})
    assert project.status == ProjectStatus.RENDERING


def _bad(**change) -> dict:
    sb = storyboard()
    sb.update(change)
    return sb


@pytest.mark.parametrize("bad", [
    _bad(scenes=[scene(1), scene(2), scene(4)]),  # 없는 입력 번호(입력 3개)
    _bad(scenes=[scene(2), scene(1), scene(3)]),  # 입력 순서를 거슬러 간다
    _bad(scenes=[scene(1, 0, 1.4), scene(2, 0, 8), scene(3, 0, 8)]),  # 장면 1.5초 미만
    _bad(scenes=[scene(1, 0, 8.1), scene(2, 0, 5), scene(3, 0, 5)]),  # 장면 8초 초과
    _bad(scenes=[scene(1, 3, 2), scene(2), scene(3)]),  # 끝이 시작보다 앞
    _bad(scenes=[scene(1, 0, 4), scene(2, 0, 4), scene(3, 0, 4)]),  # 12 + 2.5 = 14.5초
    _bad(scenes=[scene(1, 0, 8), scene(1, 8, 16), scene(1, 16, 24), scene(2, 0, 8), scene(2, 8, 16),
                 scene(2, 16, 24), scene(3, 0, 8), scene(3, 8, 15)]),  # 63 + 2.5초
    _bad(scenes=[scene(1), scene(2)]),  # 장면 2개
    _bad(scenes=[scene(1, sound="loud"), scene(2), scene(3)]),
    _bad(scenes=[scene(1, motion="spin"), scene(2), scene(3)]),
    _bad(scenes=[scene(0), scene(2), scene(3)]),
    _bad(scenes=[scene(1, -1, 4), scene(2), scene(3)]),
    _bad(hook_title=""),
    _bad(lat=37.5),  # 모르는 키
])
def test_diary_storyboard_rules(env, bad):
    project = env.uploaded()
    env.put_compose_outputs(project.id, 8)
    job = env.claim()
    with pytest.raises(InvalidJobResult):
        env.complete(job.job_id, {"storyboard": bad})
    assert project.status == ProjectStatus.PLANNING


def test_diary_storyboard_accepts_bounds_and_repeated_items(env):
    project = env.uploaded()
    sb = storyboard()
    sb["scenes"] = [scene(1, 0, 1.5, motion="zoom_in", sound="music"), scene(1, 3, 11), scene(3, 0, 8),
                    scene(3, 10, 18), scene(3, 20, 28), scene(3, 30, 38), scene(3, 40, 48), scene(3, 50, 57)]
    env.put_compose_outputs(project.id, 8)
    env.complete(env.claim().job_id, {"storyboard": sb})  # 1.5 + 8 × 6 + 7 + 2.5 = 59초
    assert project.shorts[0].end == 59.0
    assert env.jobs.for_project(project.id)[-1].payload["scenes"] == scenes(8)


def test_diary_compose_keeps_post(env):
    project = env.uploaded()
    env.put_compose_outputs(project.id)
    post = {"title": "부산 여행", "caption": "바다를 봤다", "hashtags": ["부산"]}
    env.complete(env.claim().job_id, {"storyboard": storyboard(), "post": post})
    assert project.shorts[0].post.title == "부산 여행"


# diary_render 결과·재렌더·재시도·실패

def test_diary_render_completes_with_duration(env):
    project = env.done()
    assert project.status == ProjectStatus.DONE
    assert project.shorts[0].output_name == "shorts/diary-1.mp4" and project.shorts[0].end == 17.5


def test_diary_hook_title_rerender(env):
    project = env.done()
    cmd = EditHookTitleCommand(project_id=project.id, owner_id=OWNER, short_id="diary-1", hook_title="새 제목")
    EditHookTitleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(cmd)
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.DIARY_RENDER
    assert job.payload["storyboard"]["hook_title"] == "새 제목" and job.payload["scenes"] == scenes(3)
    assert project.shorts[0].edl["hook_title"] == "부산, 사흘의 기록"  # 렌더가 끝나야 반영
    render = env.claim()
    env.complete(render.job_id, {"outputs": [{"short_id": "diary-1", "output_name": "shorts/diary-1.mp4"}]})
    assert project.status == ProjectStatus.DONE and project.shorts[0].edl["hook_title"] == "새 제목"


def test_diary_subtitle_style_is_not_editable(env):
    project = env.done()
    cmd = EditSubtitleStyleCommand(project_id=project.id, owner_id=OWNER, short_id="diary-1",
                                   style=SubtitleStyle.FULL_SUBTITLE)
    with pytest.raises(InvalidStateTransition):
        EditSubtitleStyleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(cmd)


def test_diary_render_retry_keeps_payload(env):
    project = env.composed()
    render = env.claim()
    FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(
        FailJobCommand(job_id=render.job_id, worker_id="w1", error="boom", retryable=False))
    assert project.status == ProjectStatus.FAILED and project.failed_stage == JobKind.DIARY_RENDER
    RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
    assert project.status == ProjectStatus.RENDERING
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.DIARY_RENDER and job.payload["scenes"] == scenes(3)


def test_diary_compose_retry_goes_back_to_planning(env):
    project = env.uploaded()
    compose = env.claim()
    FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(
        FailJobCommand(job_id=compose.job_id, worker_id="w1", error="boom", retryable=False))
    RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
    assert project.status == ProjectStatus.PLANNING
    assert env.jobs.for_project(project.id)[-1].kind == JobKind.DIARY_COMPOSE


def test_clips_too_long_is_final(env):
    project = env.uploaded()
    compose = env.claim()
    FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(
        FailJobCommand(job_id=compose.job_id, worker_id="w1", error="too long", retryable=True,
                       reason="clips_too_long"))
    assert project.status == ProjectStatus.FAILED and project.failure_code == FailureCode.CLIPS_TOO_LONG
    assert project.failure_reason == "영상이 너무 길어요. 클립은 3분, 합계 10분 이하로 올려 주세요"
    assert project.retries_left(SETTINGS.max_project_retries) == 0
    with pytest.raises(InvalidStateTransition):
        RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)


def test_vlog_allows_blank_memo(env):
    assert env.create(style="vlog", prompt="  ").project.kind == "vlog"


def test_diary_retry_limit_message_names_inputs(env):
    project = env.uploaded()
    for _ in range(SETTINGS.max_project_retries + 1):
        job = env.claim()
        FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(
            FailJobCommand(job_id=job.job_id, worker_id="w1", error="boom", retryable=False))
        if project.retry_count == SETTINGS.max_project_retries:
            break
        RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
    with pytest.raises(RetryLimitExceeded, match="사진·영상을 다시 올려 주세요"):
        RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project.id, OWNER)
