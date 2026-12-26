"""프로젝트 유스케이스 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.app.dtos.project_dtos import (
    ConfirmTranscriptCommand,
    CreateProjectCommand,
    EditHookTitleCommand,
    EditSubtitleStyleCommand,
    EndCardInput,
    MergePersonsCommand,
    SegmentEdit,
    SelectProtagonistCommand,
    SplitPersonCommand,
)
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    ConfirmTranscriptService,
    CreateProjectService,
    EditHookTitleService,
    EditSubtitleStyleService,
    GetProjectService,
    GetTranscriptService,
    IssueUploadUrlService,
    ListShortsService,
    MergePersonsService,
    ResetPersonsService,
    RetryProjectService,
    SelectProtagonistService,
    SplitPersonService,
)
from apps.editing.app.use_cases._shared import plan_payload, render_payload
from apps.editing.domain.errors import (
    DailyProjectLimitReached,
    InvalidStateTransition,
    InvalidUpload,
    InvalidValue,
    ProjectNotFound,
    RetryLimitExceeded,
    ServiceBusy,
    TooManyActiveProjects,
    TracksUnavailable,
    UnknownPerson,
    UnknownShort,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.person import Person, PersonTrack
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import (
    FailureCode,
    JobKind,
    JobStatus,
    MediaKind,
    ProjectStatus,
    SubtitleStyle,
)
from apps.editing.domain.value_objects.transcript import TranscriptSegment
from tests.pure.editing.fakes import (
    OWNER,
    SETTINGS,
    FakeObjectStorage,
    FixedClock,
    InMemoryJobRepository,
    InMemoryProjectRepository,
    InMemoryShortFeedbackRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
LEASE = SETTINGS.job_lease_seconds


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def create(self, size: int = 100, **kw):
        service = CreateProjectService(self.projects, self.storage, self.clock, SETTINGS)
        return service.execute(CreateProjectCommand(owner_id=OWNER, filename="a.mp4", content_type="video/mp4",
                                                    size_bytes=size, **kw))

    def complete_upload(self, project_id):
        return CompleteUploadService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(project_id, OWNER)

    def get(self, project_id):
        return GetProjectService(self.projects, self.jobs, self.storage, self.clock, SETTINGS).execute(project_id, OWNER)

    def uploaded(self, **kw):
        pid = self.create(**kw).project.id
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


def test_create_project_limits_projects_being_processed_per_user(env):
    working = [env.uploaded() for _ in range(SETTINGS.max_active_projects_per_user)]  # preprocessing
    with pytest.raises(TooManyActiveProjects):
        env.create()
    # 남의 프로젝트는 세지 않는다
    CreateProjectService(env.projects, env.storage, env.clock, SETTINGS).execute(
        CreateProjectCommand(owner_id=uuid4(), filename="a.mp4", content_type="video/mp4", size_bytes=1))
    # 사용자 선택을 기다리는 프로젝트는 세지 않는다(삭제 API가 없어 멈춘 프로젝트가 막지 않게)
    working[0].record_preprocessing(MediaKind.SPEECH, [], T0)
    assert working[0].status == ProjectStatus.AWAITING_PROTAGONIST
    env.create()
    # 업로드 대기(awaiting_upload)도 세지 않는다: 둘을 더 만들어도 진행 중은 2개다
    env.create()
    env.uploaded()  # 진행 중 3개가 된다
    with pytest.raises(TooManyActiveProjects):
        env.create()
    # 끝난(done·failed) 프로젝트도 세지 않는다
    working[1].fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)
    env.create()


def test_create_project_limits_projects_being_processed_service_wide(env):
    """서비스 전체 진행 중 상한은 사용자와 상관없이 센다. 사용자 한도보다 먼저 걸리면 ServiceBusy."""
    settings = SETTINGS.model_copy(update={"max_active_projects_total": 2})
    others = [uuid4(), uuid4()]
    for owner in others:
        pid = CreateProjectService(env.projects, env.storage, env.clock, settings).execute(
            CreateProjectCommand(owner_id=owner, filename="a.mp4", content_type="video/mp4", size_bytes=1)).project.id
        env.storage.sizes[env.projects.get(pid).source_key] = 1
        CompleteUploadService(env.projects, env.jobs, env.storage, env.clock, settings).execute(pid, owner)
    with pytest.raises(ServiceBusy) as e:
        CreateProjectService(env.projects, env.storage, env.clock, settings).execute(
            CreateProjectCommand(owner_id=OWNER, filename="a.mp4", content_type="video/mp4", size_bytes=1))
    assert str(e.value) == "지금 이용자가 많아요. 잠시 뒤 다시 시도해 주세요"
    env.projects.get(pid).fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)  # 하나가 끝나면 다시 된다
    CreateProjectService(env.projects, env.storage, env.clock, settings).execute(
        CreateProjectCommand(owner_id=OWNER, filename="a.mp4", content_type="video/mp4", size_bytes=1))


def test_create_and_transitions_lock_the_owner_first(env):
    env.uploaded()
    assert env.projects.locked_owners == [OWNER, OWNER]  # 만들기, 업로드 완료


def fill_active(env):
    """OWNER의 진행 중 프로젝트를 한도까지 채운다."""
    return [env.uploaded() for _ in range(SETTINGS.max_active_projects_per_user)]


def test_complete_upload_checks_active_limit(env):
    """만들어 둔 프로젝트를 한꺼번에 업로드 완료해 한도를 넘지 못한다."""
    waiting = [env.create().project.id for _ in range(2)]
    for pid in waiting:
        env.storage.sizes[env.projects.get(pid).source_key] = 100
    working = fill_active(env)
    with pytest.raises(TooManyActiveProjects):
        env.complete_upload(waiting[0])
    assert env.projects.get(waiting[0]).status == ProjectStatus.AWAITING_UPLOAD and not env.jobs.for_project(waiting[0])
    working[0].fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)
    assert env.complete_upload(waiting[0]).status == "preprocessing"
    with pytest.raises(TooManyActiveProjects):
        env.complete_upload(waiting[1])
    assert env.complete_upload(waiting[0]).status == "preprocessing"  # 재전송은 한도와 상관없이 멱등


def test_user_choice_transitions_check_active_limit(env):
    """주인공 선택·자막 확정·훅 제목 고침은 세지 않는 상태에서 진행 중으로 넘어가므로 한도를 본다."""
    choosing = awaiting_protagonist(env)
    review = reviewing(env)
    finished = done_project(env)
    fill_active(env)
    with pytest.raises(TooManyActiveProjects):
        select(env, choosing.id)
    with pytest.raises(TooManyActiveProjects):
        ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(
            ConfirmTranscriptCommand(project_id=review.id, owner_id=OWNER, edits=[]))
    with pytest.raises(TooManyActiveProjects):
        edit_hook(env, finished.id)
    with pytest.raises(TooManyActiveProjects):
        edit_style(env, finished.id)
    assert (choosing.status, review.status, finished.status) == (
        ProjectStatus.AWAITING_PROTAGONIST, ProjectStatus.AWAITING_TRANSCRIPT_REVIEW, ProjectStatus.DONE)


def test_repeat_select_is_not_blocked_by_active_limit(env):
    project = awaiting_protagonist(env)
    select(env, project.id)
    env.uploaded()
    env.uploaded()  # 이 프로젝트(analyzing)를 더해 진행 중 3개
    assert select(env, project.id).status == "analyzing"


def test_retry_checks_active_limit(env):
    project = env.uploaded()
    project.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)
    working = fill_active(env)
    with pytest.raises(TooManyActiveProjects):
        retry(env, project.id)
    assert project.status == ProjectStatus.FAILED and project.retry_count == 0
    working[0].fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)
    assert retry(env, project.id).status == "preprocessing"


@pytest.mark.parametrize("status, counted", [
    (ProjectStatus.AWAITING_UPLOAD, False), (ProjectStatus.UPLOADED, True), (ProjectStatus.PREPROCESSING, True),
    (ProjectStatus.AWAITING_PROTAGONIST, False), (ProjectStatus.ANALYZING, True),
    (ProjectStatus.AWAITING_TRANSCRIPT_REVIEW, False), (ProjectStatus.PLANNING, True),
    (ProjectStatus.RENDERING, True), (ProjectStatus.DONE, False), (ProjectStatus.FAILED, False),
])
def test_working_statuses_are_the_ones_counted(status, counted):
    from apps.editing.domain.value_objects.statuses import WORKING_STATUSES
    assert (status in WORKING_STATUSES) is counted


def test_create_project_limits_projects_per_24_hours(env):
    for _ in range(SETTINGS.max_daily_projects_per_user):
        env.create()  # 업로드 대기라 진행 중 한도에는 걸리지 않는다
        env.clock.advance(60)
    with pytest.raises(DailyProjectLimitReached):
        env.create()
    env.clock.current = T0 + timedelta(days=1, seconds=1)  # 첫 프로젝트가 24시간 창을 벗어난다
    env.create()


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


def test_complete_upload_twice_returns_current_project(env):
    project = env.uploaded()
    env.storage.sizes.clear()  # 다시 확인하지 않는다
    dto = env.complete_upload(project.id)
    assert dto.status == "preprocessing" and dto.id == project.id
    assert len(env.jobs.for_project(project.id)) == 1


def test_not_found(env):
    with pytest.raises(ProjectNotFound):
        env.get(uuid4())
    with pytest.raises(ProjectNotFound):
        env.complete_upload(uuid4())


def test_other_users_project_looks_missing(env):
    """남의 프로젝트는 조회도 변경도 '없음'으로 답한다(존재를 알리지 않는다)."""
    project = env.uploaded()
    other = uuid4()
    services = [
        GetProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS),
        CompleteUploadService(env.projects, env.jobs, env.storage, env.clock, SETTINGS),
        GetTranscriptService(env.projects),
        ListShortsService(env.projects, InMemoryShortFeedbackRepository(), env.storage, SETTINGS),
        RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS),
        IssueUploadUrlService(env.projects, env.storage, SETTINGS),
    ]
    for service in services:
        with pytest.raises(ProjectNotFound):
            service.execute(project.id, other)
    with pytest.raises(ProjectNotFound):
        SelectProtagonistService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(
            SelectProtagonistCommand(project_id=project.id, owner_id=other, person_ids=[], blur_enabled=False))
    with pytest.raises(ProjectNotFound):
        ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(
            ConfirmTranscriptCommand(project_id=project.id, owner_id=other, edits=[]))


def test_created_project_belongs_to_caller(env):
    assert env.projects.get(env.create().project.id).owner_id == OWNER


def test_get_project_includes_thumbnail_urls(env):
    project = env.uploaded()
    project.record_preprocessing(MediaKind.SPEECH, [Person("p1", "persons/p1.jpg")], T0)
    dto = env.get(project.id)
    assert dto.media_kind == "speech" and dto.failure_code is None
    assert dto.persons[0].person_id == "p1"
    assert dto.persons[0].thumbnail_url == f"https://fake/get/projects/{project.id}/artifacts/persons/p1.jpg"
    assert env.storage.get_filenames[f"projects/{project.id}/artifacts/persons/p1.jpg"] is None  # 썸네일은 inline


def awaiting_protagonist(env, media_kind=MediaKind.SPEECH, **kw):
    project = env.uploaded(**kw)
    project.record_preprocessing(media_kind, [Person("p1", "persons/p1.jpg")], T0)
    return project


def select(env, project_id, person_ids=("p1",), blur=True, reframe=True):
    service = SelectProtagonistService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    return service.execute(SelectProtagonistCommand(project_id=project_id, owner_id=OWNER, person_ids=list(person_ids),
                                                    blur_enabled=blur, reframe_enabled=reframe))


def test_select_protagonist_creates_analyze_job(env):
    project = awaiting_protagonist(env)
    dto = select(env, project.id)
    assert dto.status == "analyzing" and dto.protagonist_person_ids == ["p1"] and dto.blur_enabled
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.ANALYZE
    assert job.payload == {"media_kind": "speech", "protagonist_person_ids": ["p1"], "protagonist_track_ids": [], "blur_enabled": True}


def test_select_reframe_off_is_kept_and_differs_on_repeat(env):
    project = awaiting_protagonist(env)
    assert project.reframe_enabled  # 기본 켬
    dto = select(env, project.id, reframe=False)
    assert dto.reframe_enabled is False and project.reframe_enabled is False
    assert select(env, project.id, reframe=False).status == "analyzing"  # 같은 선택의 재전송
    with pytest.raises(InvalidStateTransition):
        select(env, project.id, reframe=True)


def test_select_unknown_person(env):
    project = awaiting_protagonist(env)
    with pytest.raises(UnknownPerson):
        select(env, project.id, person_ids=["zz"])
    assert len(env.jobs.for_project(project.id)) == 1


def test_select_repeat_is_idempotent(env):
    project = awaiting_protagonist(env)
    first = select(env, project.id)
    env.clock.advance(5)
    again = select(env, project.id)
    assert again == first
    assert [j.kind for j in env.jobs.for_project(project.id)] == [JobKind.PREPROCESS, JobKind.ANALYZE]
    with pytest.raises(InvalidStateTransition):
        select(env, project.id, blur=False)


def test_select_in_wrong_state(env):
    project = env.uploaded()
    with pytest.raises(InvalidStateTransition):
        select(env, project.id)


def three_persons(env):
    project = env.uploaded()
    project.record_preprocessing(MediaKind.SPEECH, [Person(f"p{i}", f"persons/p{i}.jpg") for i in (1, 2, 3)], T0)
    return project


def merge(env, project_id, person_ids, owner=OWNER):
    service = MergePersonsService(env.projects, env.storage, env.clock, SETTINGS)
    return service.execute(MergePersonsCommand(project_id=project_id, owner_id=owner, person_ids=list(person_ids)))


def reset(env, project_id, owner=OWNER):
    return ResetPersonsService(env.projects, env.storage, env.clock, SETTINGS).execute(project_id, owner)


def test_merge_persons_shows_one_person_and_creates_no_job(env):
    project = three_persons(env)
    jobs = len(env.jobs.for_project(project.id))
    env.clock.advance(5)
    dto = merge(env, project.id, ["p3", "p1"])
    assert [p.person_id for p in dto.persons] == ["p1", "p2"]
    assert dto.persons[0].thumbnail_url == f"https://fake/get/projects/{project.id}/artifacts/persons/p1.jpg"
    url = f"https://fake/get/projects/{project.id}/artifacts/persons"
    assert [(m.person_id, m.thumbnail_url) for m in dto.persons[0].members] == [("p1", f"{url}/p1.jpg"),
                                                                                 ("p3", f"{url}/p3.jpg")]
    assert [(m.person_id, m.thumbnail_url) for m in dto.persons[1].members] == [("p2", f"{url}/p2.jpg")]
    assert dto.status == "awaiting_protagonist" and dto.updated_at == env.clock.now()
    assert env.projects.locked == {project.id} and len(env.jobs.for_project(project.id)) == jobs


def test_merge_errors(env):
    project = three_persons(env)
    with pytest.raises(UnknownPerson):
        merge(env, project.id, ["p1", "zz"])
    with pytest.raises(InvalidValue):
        merge(env, project.id, ["p1"])
    with pytest.raises(ProjectNotFound):
        merge(env, project.id, ["p1", "p2"], owner=uuid4())
    with pytest.raises(ProjectNotFound):
        reset(env, project.id, owner=uuid4())
    select(env, project.id)
    with pytest.raises(InvalidStateTransition):
        merge(env, project.id, ["p1", "p2"])
    with pytest.raises(InvalidStateTransition):
        reset(env, project.id)


def test_reset_persons_shows_preprocess_groups(env):
    project = three_persons(env)
    merge(env, project.id, ["p1", "p2"])
    dto = reset(env, project.id)
    assert [p.person_id for p in dto.persons] == ["p1", "p2", "p3"]


def test_merged_protagonist_reaches_every_worker_payload(env):
    """analyze·plan·render payload의 주인공 id는 묶음의 원래 id 전부, 고르지 않은 인물은 빠진다(블러 대상)."""
    project = three_persons(env)
    merge(env, project.id, ["p1", "p3"])
    dto = select(env, project.id, person_ids=["p1"])
    assert dto.protagonist_person_ids == ["p1", "p3"]
    assert env.jobs.for_project(project.id)[-1].payload["protagonist_person_ids"] == ["p1", "p3"]
    assert env.jobs.for_project(project.id)[-1].payload["protagonist_track_ids"] == []
    project.record_analysis([], T0)
    assert plan_payload(project)["protagonist_person_ids"] == ["p1", "p3"]
    project.confirm_transcript({}, T0)
    project.record_plan([Short("a", 0, "A", SubtitleStyle.HIGHLIGHT, 0, 5, {})], T0)
    payload = render_payload(project, project.shorts)
    assert payload["protagonist_person_ids"] == ["p1", "p3"] and payload["blur_enabled"] is True


def tracked_persons(env):
    """p1: t1, t2(썸네일), t3(얼굴 없음) / p2: t4."""
    project = env.uploaded()
    thumb = lambda t: PersonTrack(t, f"tracks/{t}.jpg")  # noqa: E731
    project.record_preprocessing(MediaKind.SPEECH, [
        Person("p1", "persons/p1.jpg", tracks=(thumb("t1"), thumb("t2"), PersonTrack("t3"))),
        Person("p2", "persons/p2.jpg", tracks=(thumb("t4"),)),
    ], T0)
    return project


def split(env, project_id, track_ids, owner=OWNER):
    service = SplitPersonService(env.projects, env.storage, env.clock, SETTINGS)
    return service.execute(SplitPersonCommand(project_id=project_id, owner_id=owner, track_ids=list(track_ids)))


def test_split_person_shows_new_person_with_tracks_and_creates_no_job(env):
    project = tracked_persons(env)
    jobs = len(env.jobs.for_project(project.id))
    env.clock.advance(5)
    dto = split(env, project.id, ["t2"])
    url = f"https://fake/get/projects/{project.id}/artifacts"
    assert [p.person_id for p in dto.persons] == ["p1", "s1", "p2"]
    p1, s1, _ = dto.persons
    assert p1.thumbnail_url == f"{url}/tracks/t1.jpg"  # 원래 썸네일이 떼어 낸 얼굴일 수 있다
    assert [(t.track_id, t.thumbnail_url) for t in p1.members[0].tracks] == [("t1", f"{url}/tracks/t1.jpg"),
                                                                             ("t3", None)]
    assert (s1.thumbnail_url, s1.members[0].split_from) == (f"{url}/tracks/t2.jpg", "p1")
    assert [t.track_id for t in s1.members[0].tracks] == ["t2"] and p1.members[0].split_from is None
    assert dto.status == "awaiting_protagonist" and dto.updated_at == env.clock.now()
    assert env.projects.locked == {project.id} and len(env.jobs.for_project(project.id)) == jobs


def test_split_errors(env):
    project = tracked_persons(env)
    with pytest.raises(ProjectNotFound):
        split(env, project.id, ["t2"], owner=uuid4())
    with pytest.raises(InvalidValue):
        split(env, project.id, ["t4"])  # 인물의 트랙 전부
    old = three_persons(env)  # 트랙 목록이 없는 예전 결과
    with pytest.raises(TracksUnavailable):
        split(env, old.id, ["t1"])
    select(env, project.id)
    with pytest.raises(InvalidStateTransition):
        split(env, project.id, ["t2"])


def test_reset_persons_removes_split_persons(env):
    project = tracked_persons(env)
    split(env, project.id, ["t2"])
    dto = reset(env, project.id)
    assert [p.person_id for p in dto.persons] == ["p1", "p2"]
    assert [t.track_id for t in dto.persons[0].members[0].tracks] == ["t1", "t2", "t3"]


def test_split_protagonist_reaches_every_worker_payload_as_track_ids(env):
    """떼어 낸 낯선 얼굴(t2)은 주인공 어디에도 없다. p1을 person_id로 보내면 작업자가 t2를 흐리지 않는다."""
    project = tracked_persons(env)
    split(env, project.id, ["t2"])
    dto = select(env, project.id, person_ids=["p1", "p2"])
    assert dto.protagonist_person_ids == ["p1", "p2"]
    payload = env.jobs.for_project(project.id)[-1].payload
    assert (payload["protagonist_person_ids"], payload["protagonist_track_ids"]) == (["p2"], ["t1", "t3"])
    project.record_analysis([], T0)
    assert (plan_payload(project)["protagonist_person_ids"], plan_payload(project)["protagonist_track_ids"]) == (
        ["p2"], ["t1", "t3"])
    project.confirm_transcript({}, T0)
    project.record_plan([Short("a", 0, "A", SubtitleStyle.HIGHLIGHT, 0, 5, {})], T0)
    payload = render_payload(project, project.shorts)
    assert (payload["protagonist_person_ids"], payload["protagonist_track_ids"]) == (["p2"], ["t1", "t3"])


def reviewing(env, **kw):
    project = awaiting_protagonist(env, **kw)
    select(env, project.id)
    project.record_analysis([TranscriptSegment("s1", 0, 1, "hi"), TranscriptSegment("s2", 1, 2, "yo")], T0)
    return project


def test_get_transcript(env):
    project = reviewing(env)
    segments = GetTranscriptService(env.projects).execute(project.id, OWNER)
    assert [(s.segment_id, s.start, s.end, s.text) for s in segments] == [("s1", 0, 1, "hi"), ("s2", 1, 2, "yo")]


def test_confirm_transcript_creates_plan_job(env):
    project = reviewing(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    dto = service.execute(ConfirmTranscriptCommand(project_id=project.id, owner_id=OWNER, edits=[SegmentEdit(segment_id="s2", text="YO")]))
    assert dto.status == "planning"
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.PLAN
    assert job.payload == {
        "media_kind": "speech",
        "transcript": [
            {"segment_id": "s1", "start": 0, "end": 1, "text": "hi"},
            {"segment_id": "s2", "start": 1, "end": 2, "text": "YO"},
        ],
        "end_card": {"channel_name": None, "video_url": None},
        "protagonist_person_ids": ["p1"], "protagonist_track_ids": [],
        "reframe_enabled": True,
    }


def test_plan_payload_includes_end_card(env):
    project = reviewing(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    service.execute(ConfirmTranscriptCommand(
        project_id=project.id, owner_id=OWNER, edits=[],
        end_card=EndCardInput(channel_name="내 채널", video_url="https://youtu.be/x")))
    job = env.jobs.for_project(project.id)[-1]
    assert job.payload["end_card"] == {"channel_name": "내 채널", "video_url": "https://youtu.be/x"}


def test_create_project_keeps_prompt(env):
    created = env.create(prompt="  웃긴 장면만 30초로 ")
    assert created.project.prompt == "웃긴 장면만 30초로" and created.project.prompt_note is None
    assert env.create(prompt=" ").project.prompt is None


def test_plan_payload_has_prompt(env):
    project = reviewing(env, prompt="웃긴 장면만 30초로")
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    service.execute(ConfirmTranscriptCommand(project_id=project.id, owner_id=OWNER, edits=[]))
    job = env.jobs.for_project(project.id)[-1]
    assert job.kind == JobKind.PLAN and job.payload["prompt"] == "웃긴 장면만 30초로"
    assert plan_payload(project)["prompt"] == "웃긴 장면만 30초로"


def test_plan_payload_prompt_null_without_prompt(env):
    """지시가 없으면 payload에 키를 넣지 않아 지금과 같다. 작업자는 payload.get("prompt")로 읽어 null이다."""
    project = reviewing(env)
    assert "prompt" not in plan_payload(project)
    assert plan_payload(project).get("prompt") is None


def test_confirm_transcript_rejects_duplicate_segment_ids(env):
    project = reviewing(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    edits = [SegmentEdit(segment_id="s1", text="a"), SegmentEdit(segment_id="s1", text="b")]
    with pytest.raises(InvalidValue):
        service.execute(ConfirmTranscriptCommand(project_id=project.id, owner_id=OWNER, edits=edits))
    assert project.status == ProjectStatus.AWAITING_TRANSCRIPT_REVIEW


def test_confirm_transcript_empty_text_keeps_segment(env):
    project = reviewing(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    service.execute(ConfirmTranscriptCommand(project_id=project.id, owner_id=OWNER, edits=[SegmentEdit(segment_id="s1", text="")]))
    assert [(s.segment_id, s.text) for s in project.transcript] == [("s1", ""), ("s2", "yo")]


def test_confirm_transcript_wrong_state(env):
    project = awaiting_protagonist(env)
    service = ConfirmTranscriptService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    with pytest.raises(InvalidStateTransition):
        service.execute(ConfirmTranscriptCommand(project_id=project.id, owner_id=OWNER, edits=[]))


def test_list_shorts_with_download_urls(env):
    project = reviewing(env)
    project.confirm_transcript({}, T0)
    project.record_plan([Short("a", 0, "A", SubtitleStyle.HIGHLIGHT, 0, 5, {}),
                         Short("b", 1, "B", SubtitleStyle.FULL_SUBTITLE, 5, 9, {})], T0)
    service = ListShortsService(env.projects, InMemoryShortFeedbackRepository(), env.storage, SETTINGS)
    assert [s.download_url for s in service.execute(project.id, OWNER)] == [None, None]
    project.record_render({"a": "out/a.mp4", "b": "out/b.mp4"}, T0)
    shorts = service.execute(project.id, OWNER)
    assert [(s.short_id, s.index, s.title, s.style, s.hook_title) for s in shorts] == [
        ("a", 0, "A", "highlight", None), ("b", 1, "B", "full_subtitle", None)]
    assert shorts[0].download_url == f"https://fake/get/projects/{project.id}/artifacts/out/a.mp4"
    assert env.storage.get_filenames[f"projects/{project.id}/artifacts/out/b.mp4"] == "short-2.mp4"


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
    service.execute(ConfirmTranscriptCommand(project_id=pid, owner_id=OWNER, edits=[]))
    assert env.projects.locked == {pid}


# GetProject 정리(F-7)


def running_job(env, project, kind=JobKind.PREPROCESS, attempts=SETTINGS.job_max_attempts):
    """project의 마지막 작업을 attempts번 받은 상태로 둔다."""
    job = env.jobs.latest_for_project(project.id, kind)
    for _ in range(attempts):
        job.claim("w1", env.clock.now(), LEASE)
        if job.attempts < attempts:
            env.clock.advance(LEASE)
    return job


def test_get_project_reaps_expired_exhausted_job(env):
    project = env.uploaded()
    job = running_job(env, project)
    env.clock.advance(LEASE - 1)
    assert env.get(project.id).status == "preprocessing"  # 리스가 아직 남았다
    env.clock.advance(1)
    dto = env.get(project.id)
    assert dto.status == "failed" and dto.failure_code == "lease_expired"
    assert job.status == JobStatus.FAILED
    assert env.projects.locked == {project.id} and job.id in env.jobs.locked


def test_get_project_does_not_reap_job_with_attempts_left(env):
    project = env.uploaded()
    running_job(env, project, attempts=1)
    env.clock.advance(LEASE * 10)
    assert env.get(project.id).status == "preprocessing"


def test_get_project_fails_job_left_in_queue_past_timeout_and_retry_works(env):
    project = env.uploaded()
    timeout = SETTINGS.job_queue_timeout_seconds
    env.clock.advance(timeout - 1)
    assert env.get(project.id).status == "preprocessing"
    env.clock.advance(1)
    dto = env.get(project.id)
    assert dto.status == "failed" and dto.failure_code == "worker_unavailable"
    assert dto.failure_reason == "지금 처리 서버가 응답하지 않아요. 잠시 뒤 다시 시도해 주세요"
    assert dto.failed_stage == "preprocess" and dto.retries_left == SETTINGS.max_project_retries
    [job] = env.jobs.for_project(project.id)
    assert job.status == JobStatus.FAILED and job.last_error == "queue timeout"
    assert job.id in env.jobs.locked
    dto = retry(env, project.id)
    assert dto.status == "preprocessing"
    assert [j.status for j in env.jobs.for_project(project.id)] == [JobStatus.FAILED, JobStatus.QUEUED]


def test_get_project_keeps_queued_job_past_timeout_while_worker_is_alive(env):
    """작업자가 최근에 다른 작업을 받았거나 긴 작업을 처리 중이면 줄이 밀린 것이다. 대기 기한으로 실패시키지 않는다."""
    waiting = env.uploaded()
    busy = env.uploaded()
    job = running_job(env, busy, attempts=1)  # T0에 받았다
    env.clock.advance(SETTINGS.job_queue_timeout_seconds)
    job.heartbeat("w1", env.clock.now(), LEASE)  # 받은 지 오래지만 리스가 남았다
    assert env.get(waiting.id).status == "preprocessing"
    env.clock.advance(LEASE)  # 리스도 끝났고 최근 claim도 없다
    other = env.uploaded()
    env.clock.advance(1)
    env.jobs.latest_for_project(other.id, JobKind.PREPROCESS).claim("w1", env.clock.now(), LEASE)
    env.clock.advance(SETTINGS.worker_alive_seconds - 1)
    assert env.get(waiting.id).status == "preprocessing"  # 최근 claim이 있다
    env.jobs.latest_for_project(other.id, JobKind.PREPROCESS).succeed("w1", env.clock.now())
    env.clock.advance(2)
    assert env.get(waiting.id).status == "failed"


# 재시도(F-5)


def retry(env, project_id):
    return RetryProjectService(env.projects, env.jobs, env.storage, env.clock, SETTINGS).execute(project_id, OWNER)


def test_retry_failed_project_enqueues_same_stage_with_same_payload(env):
    project = awaiting_protagonist(env)
    select(env, project.id, person_ids=["p1"], blur=False)
    analyze = running_job(env, project, kind=JobKind.ANALYZE, attempts=1)
    analyze.fail("w1", "boom", False, env.clock.now(), backoff_seconds=0)
    project.fail(FailureCode.JOB_FAILED, JobKind.ANALYZE, env.clock.now())
    env.clock.advance(10)

    dto = retry(env, project.id)
    assert dto.status == "analyzing" and dto.failure_code is None and dto.failure_reason is None
    assert project.failed_stage is None and env.projects.locked == {project.id}
    new = env.jobs.for_project(project.id)[-1]
    assert new.id != analyze.id and new.kind == JobKind.ANALYZE and new.status == JobStatus.QUEUED
    assert new.payload == analyze.payload and new.available_at == env.clock.now()
    assert new.max_attempts == SETTINGS.job_max_attempts


def test_retry_requires_failed_project(env):
    project = env.uploaded()
    with pytest.raises(InvalidStateTransition):
        retry(env, project.id)
    with pytest.raises(ProjectNotFound):
        retry(env, uuid4())


def test_retry_limit_comes_from_settings(env):
    assert SETTINGS.max_project_retries == 3  # 기본값
    settings = SETTINGS.model_copy(update={"max_project_retries": 1})
    project = env.uploaded()
    project.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, env.clock.now())
    service = RetryProjectService(env.projects, env.jobs, env.storage, env.clock, settings)
    service.execute(project.id, OWNER)
    project.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, env.clock.now())
    with pytest.raises(RetryLimitExceeded):
        service.execute(project.id, OWNER)


def test_project_not_found_does_not_echo_id(env):
    missing = uuid4()
    with pytest.raises(ProjectNotFound) as e:
        retry(env, missing)
    assert str(missing) not in str(e.value)


# 업로드 URL 재발급(F-5)


def issue_upload_url(env, project_id):
    return IssueUploadUrlService(env.projects, env.storage, SETTINGS).execute(project_id, OWNER)


def test_issue_upload_url_in_awaiting_upload(env):
    pid = env.create().project.id
    project = env.projects.get(pid)
    env.storage.put_content_types.clear()
    created = issue_upload_url(env, pid)
    assert created.project.id == pid and created.project.status == "awaiting_upload"
    assert created.upload_url == f"https://fake/put/{project.source_key}"
    assert created.upload_headers == {"Content-Type": "video/mp4"}
    assert env.storage.put_content_types[project.source_key] == "video/mp4"
    assert env.storage.put_content_lengths[project.source_key] == 100


def test_upload_url_uses_upload_expiry_and_others_keep_presign_expiry(env):
    """업로드 PUT URL만 upload_presign_expires_seconds, 원본 읽기 URL은 presign_expires_seconds."""
    pid = env.create().project.id
    project = env.projects.get(pid)
    assert env.storage.put_expires[project.source_key] == SETTINGS.upload_presign_expires_seconds == 1800
    issue_upload_url(env, pid)
    assert env.storage.put_expires[project.source_key] == 1800
    env.storage.sizes[project.source_key] = 100
    env.complete_upload(pid)
    assert env.storage.get_expires[project.source_key] == SETTINGS.presign_expires_seconds


def test_issue_upload_url_after_upload_rejected(env):
    project = env.uploaded()
    with pytest.raises(InvalidStateTransition):
        issue_upload_url(env, project.id)
    with pytest.raises(ProjectNotFound):
        issue_upload_url(env, uuid4())


# 훅 제목 고치기


def done_project(env):
    project = reviewing(env)
    project.confirm_transcript({}, T0)
    edl = {"version": 1, "cuts": [{"start": 0, "end": 5}], "hook_title": "때렸으면"}
    project.record_plan([Short("a", 0, "A", SubtitleStyle.HIGHLIGHT, 0, 5, edl),
                         Short("b", 1, "B", SubtitleStyle.FULL_SUBTITLE, 5, 9, edl)], T0)
    project.record_render({"a": "out/a.mp4", "b": "out/b.mp4"}, T0)
    return project


def edit_hook(env, project_id, short_id="b", hook_title="떼쓰면"):
    service = EditHookTitleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    return service.execute(EditHookTitleCommand(project_id=project_id, owner_id=OWNER, short_id=short_id,
                                                hook_title=hook_title))


def test_edit_hook_title_enqueues_render_of_that_short(env):
    project = done_project(env)
    before = len(env.jobs.for_project(project.id))
    env.projects.locked.clear()
    dto = edit_hook(env, project.id)
    assert dto.status == "rendering" and env.projects.locked == {project.id}
    jobs = env.jobs.for_project(project.id)
    assert len(jobs) == before + 1
    job = jobs[-1]
    assert job.kind == JobKind.RENDER
    assert set(job.payload) == {"protagonist_person_ids", "protagonist_track_ids", "blur_enabled", "shorts"}
    assert job.payload["protagonist_person_ids"] == ["p1"] and job.payload["blur_enabled"] is True
    [short] = job.payload["shorts"]
    assert short == {"short_id": "b", "index": 1, "title": "B", "style": "full_subtitle", "start": 5, "end": 9,
                     "edl": {"version": 1, "cuts": [{"start": 0, "end": 5}], "hook_title": "떼쓰면"}}


def test_edit_hook_title_same_value_creates_no_job(env):
    project = done_project(env)
    before = len(env.jobs.for_project(project.id))
    dto = edit_hook(env, project.id, hook_title="때렸으면")
    assert dto.status == "done" and len(env.jobs.for_project(project.id)) == before


def test_edit_hook_title_errors(env):
    project = done_project(env)
    with pytest.raises(UnknownShort):
        edit_hook(env, project.id, short_id="zz")
    edit_hook(env, project.id)
    with pytest.raises(InvalidStateTransition):  # 다시 만드는 중
        edit_hook(env, project.id, hook_title="다른 제목")
    service = EditHookTitleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    with pytest.raises(ProjectNotFound):
        service.execute(EditHookTitleCommand(project_id=project.id, owner_id=uuid4(), short_id="b",
                                             hook_title="x"))


# 자막 스타일 바꾸기


def edit_style(env, project_id, short_id="b", style="highlight", owner_id=OWNER):
    service = EditSubtitleStyleService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
    return service.execute(EditSubtitleStyleCommand(project_id=project_id, owner_id=owner_id, short_id=short_id,
                                                    style=style))


def test_edit_subtitle_style_enqueues_render_of_that_short(env):
    project = done_project(env)
    before = len(env.jobs.for_project(project.id))
    env.projects.locked.clear()
    dto = edit_style(env, project.id)
    assert dto.status == "rendering" and env.projects.locked == {project.id}
    jobs = env.jobs.for_project(project.id)
    assert len(jobs) == before + 1
    job = jobs[-1]
    assert job.kind == JobKind.RENDER
    assert set(job.payload) == {"protagonist_person_ids", "protagonist_track_ids", "blur_enabled", "shorts"}
    [short] = job.payload["shorts"]
    assert short == {"short_id": "b", "index": 1, "title": "B", "style": "highlight", "start": 5, "end": 9,
                     "edl": {"version": 1, "cuts": [{"start": 0, "end": 5}], "hook_title": "때렸으면"}}
    assert project.shorts[1].style == SubtitleStyle.FULL_SUBTITLE  # 결과가 올 때까지 예전 스타일


def test_edit_subtitle_style_same_value_creates_no_job(env):
    project = done_project(env)
    before = len(env.jobs.for_project(project.id))
    dto = edit_style(env, project.id, style="full_subtitle")
    assert dto.status == "done" and len(env.jobs.for_project(project.id)) == before


def test_edit_subtitle_style_errors(env):
    project = done_project(env)
    with pytest.raises(UnknownShort):
        edit_style(env, project.id, short_id="zz")
    edit_style(env, project.id)
    with pytest.raises(InvalidStateTransition):  # 다시 만드는 중
        edit_style(env, project.id, short_id="a", style="full_subtitle")
    with pytest.raises(ProjectNotFound):
        edit_style(env, project.id, owner_id=uuid4())


def test_list_shorts_includes_hook_title(env):
    project = done_project(env)
    shorts = ListShortsService(env.projects, InMemoryShortFeedbackRepository(), env.storage,
                               SETTINGS).execute(project.id, OWNER)
    assert [s.hook_title for s in shorts] == ["때렸으면", "때렸으면"]


def test_list_shorts_includes_cuts_in_order(env):
    project = reviewing(env)
    project.confirm_transcript({}, T0)
    cuts = [{"start": 1, "end": 4}, {"start": 30.5, "end": 38}]
    project.record_plan([Short("a", 0, "A", SubtitleStyle.HIGHLIGHT, 1, 38, {"version": 1, "cuts": cuts}),
                         Short("b", 1, "B", SubtitleStyle.HIGHLIGHT, 40, 45, {})], T0)
    a, b = ListShortsService(env.projects, InMemoryShortFeedbackRepository(), env.storage,
                             SETTINGS).execute(project.id, OWNER)
    assert [(c.start, c.end) for c in a.cuts] == [(1, 4), (30.5, 38)]
    assert b.cuts == []


def _owned(owner, minutes: int, filename: str = "a.mp4"):
    from datetime import timedelta

    from apps.editing.domain.entities.project import Project

    return Project.create(project_id=uuid4(), owner_id=owner, filename=filename, content_type="video/mp4",
                          size_bytes=10, max_size_bytes=100, now=T0 + timedelta(minutes=minutes))


def test_list_projects_newest_first_only_mine_with_pages():
    from apps.editing.app.use_cases.project_use_cases import ListProjectsService

    projects = InMemoryProjectRepository()
    mine = [_owned(OWNER, m, f"{m}.mp4") for m in (1, 3, 2)]
    for p in [*mine, _owned(uuid4(), 9, "남의 것.mp4")]:
        projects.add(p)
    service = ListProjectsService(projects)

    first = service.execute(OWNER, limit=2, offset=0)
    assert [i.filename for i in first.items] == ["3.mp4", "2.mp4"] and first.next_offset == 2
    second = service.execute(OWNER, limit=2, offset=2)
    assert [i.filename for i in second.items] == ["1.mp4"] and second.next_offset is None
    item = second.items[0]
    assert (item.status, item.failure_code, item.created_at) == ("awaiting_upload", None, mine[0].created_at)
    assert (item.kind, item.shorts_count) == ("video", 0)
    assert service.execute(uuid4(), limit=2, offset=0).items == []
