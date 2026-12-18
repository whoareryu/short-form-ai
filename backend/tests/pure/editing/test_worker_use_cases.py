"""작업자 유스케이스 테스트."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.app.dtos.job_dtos import (
    ArtifactUrlsCommand,
    ClaimJobCommand,
    CompleteJobCommand,
    FailJobCommand,
    JobWorkerCommand,
)
from apps.editing.app.dtos.edl import Edl
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.use_cases.worker_use_cases import (
    ClaimJobService,
    CompleteJobService,
    FailJobService,
    HeartbeatJobService,
    IssueArtifactUrlsService,
)
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import (
    InvalidArtifactName,
    InvalidJobResult,
    InvalidStateTransition,
    InvalidValue,
    JobNotFound,
    LeaseLost,
    StorageUnavailable,
)
from apps.editing.domain.value_objects.person import PersonTrack
from apps.editing.domain.value_objects.prompt_note import PromptNote, PromptNoteStatus
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind, JobStatus, ProjectStatus, SubtitleStyle
from tests.pure.editing.fakes import (
    SETTINGS,
    FakeObjectStorage,
    FixedClock,
    InMemoryJobRepository,
    InMemoryProjectRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
LEASE = SETTINGS.job_lease_seconds
PERSONS = {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "persons/p1.jpg"}]}
EDL_A = {"version": 1, "cuts": [{"start": 0, "end": 2}, {"start": 3, "end": 5}],
         "subtitles": [{"start": 0, "end": 1, "text": "hi"}]}
EDL_B = {"version": 1, "cuts": [{"start": 5, "end": 9}]}
SHORTS = {"shorts": [
    {"short_id": "a", "title": "A", "style": "highlight", "start": 0, "end": 5, "edl": EDL_A},
    {"short_id": "b", "title": "B", "style": "full_subtitle", "start": 5, "end": 9, "edl": EDL_B},
]}
OUTPUTS = {"outputs": [{"short_id": "a", "output_name": "out/a.mp4"}, {"short_id": "b", "output_name": "out/b.mp4"}]}


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def project_preprocessing(self, **kw) -> Project:
        """업로드가 끝나 preprocess 작업이 대기 중인 프로젝트."""
        project = Project.create(project_id=uuid4(), owner_id=uuid4(), filename="a.mp4", content_type="video/mp4",
                                 size_bytes=10, max_size_bytes=100, now=self.clock.now(), **kw)
        project.mark_uploaded(10, self.clock.now())
        project.start_preprocessing(self.clock.now())
        self.projects.add(project)
        self.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PREPROCESS,
                                  payload={}, max_attempts=SETTINGS.job_max_attempts, now=self.clock.now()))
        return project

    def put_artifacts(self, job_id, result):
        """작업자가 결과에 적은 산출물을 저장소에 올린 것처럼 둔다."""
        project = self.projects.get(self.jobs.get(job_id).project_id)
        names = [p.get("thumbnail_name") for p in result.get("persons", []) if isinstance(p, dict)]
        names += [tr.get("thumbnail_name") for p in result.get("persons", []) if isinstance(p, dict)
                  for tr in p.get("tracks") or [] if isinstance(tr, dict)]
        names += [o.get("output_name") for o in result.get("outputs", []) if isinstance(o, dict)]
        for name in names:
            if isinstance(name, str) and ".." not in name and not name.startswith("/"):
                self.storage.sizes[f"projects/{project.id}/artifacts/{name}"] = 1

    def claim(self, worker_id="w1", kinds=None):
        service = ClaimJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS)
        return service.execute(ClaimJobCommand(worker_id=worker_id, kinds=kinds))

    def complete(self, job_id, result, worker_id="w1", upload=True, settings=SETTINGS):
        if upload and self.jobs.get(job_id) is not None:
            self.put_artifacts(job_id, result)
        service = CompleteJobService(self.projects, self.jobs, self.storage, self.clock, settings)
        service.execute(CompleteJobCommand(job_id=job_id, worker_id=worker_id, result=result))

    def fail(self, job_id, retryable, worker_id="w1"):
        service = FailJobService(self.projects, self.jobs, self.clock, SETTINGS)
        service.execute(FailJobCommand(job_id=job_id, worker_id=worker_id, error="/srv/x.py boom", retryable=retryable))

    def heartbeat(self, job_id, worker_id="w1"):
        service = HeartbeatJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS)
        return service.execute(JobWorkerCommand(job_id=job_id, worker_id=worker_id))

    def run(self, result):
        """다음 작업을 받아 결과로 완료한다."""
        claimed = self.claim()
        self.clock.advance(1)
        self.complete(claimed.job_id, result)
        self.clock.advance(1)
        return claimed


@pytest.fixture
def env() -> Env:
    return Env()


def test_claim_returns_job_with_source_url(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    assert claimed.project_id == project.id and claimed.kind == "preprocess"
    assert claimed.attempt == 1 and claimed.payload == {}
    assert claimed.source_url == f"https://fake/get/{project.source_key}"
    assert claimed.lease_expires_at == env.jobs.get(claimed.job_id).lease_expires_at
    assert env.claim("w2") is None


def test_claim_filters_kinds_and_orders_by_created_at(env):
    first = env.project_preprocessing()
    env.clock.advance(1)
    env.project_preprocessing()
    assert env.claim(kinds=["render"]) is None
    assert env.claim(kinds=["preprocess"]).project_id == first.id


def test_claim_rejects_unknown_kind(env):
    with pytest.raises(InvalidValue):
        env.claim(kinds=["nope"])


def test_claim_reaps_expired_exhausted_jobs(env):
    project = env.project_preprocessing()
    for worker in ("w1", "w2"):  # max_attempts=2 소진
        assert env.claim(worker) is not None
        env.clock.advance(LEASE)
    other = env.project_preprocessing()
    claimed = env.claim("w3")
    assert claimed.project_id == other.id
    [job] = env.jobs.for_project(project.id)
    assert job.status == JobStatus.FAILED and job.last_error == "lease expired"
    assert project.status == ProjectStatus.FAILED
    assert project.failure_code == FailureCode.LEASE_EXPIRED and project.failed_stage == JobKind.PREPROCESS
    assert project.failure_reason == "preprocess 단계 처리 시간이 초과되었습니다"


def test_heartbeat_extends_lease_and_returns_fresh_source_url(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.clock.advance(30)
    lease = env.heartbeat(claimed.job_id)
    assert lease.lease_expires_at == env.clock.now() + timedelta(seconds=LEASE)
    assert lease.source_url == f"https://fake/get/{project.source_key}"
    with pytest.raises(LeaseLost):
        env.heartbeat(claimed.job_id, worker_id="w2")
    with pytest.raises(JobNotFound):
        env.heartbeat(uuid4())


def test_heartbeat_extends_lease_without_source_url_when_storage_unavailable(env):
    """URL 발급이 실패해도 리스는 연장하고 source_url만 비운다."""
    env.project_preprocessing()
    claimed = env.claim()
    env.clock.advance(30)

    def broken_presign_get(key, *, expires_seconds, download_filename=None):
        raise StorageUnavailable("저장소 오류")

    env.storage.presign_get = broken_presign_get
    lease = env.heartbeat(claimed.job_id)
    assert lease.source_url is None
    assert lease.lease_expires_at == env.clock.now() + timedelta(seconds=LEASE)
    assert env.jobs.get(claimed.job_id).lease_expires_at == lease.lease_expires_at


def test_heartbeat_after_lease_expired_but_not_reclaimed(env):
    env.project_preprocessing()
    claimed = env.claim()
    env.clock.advance(LEASE + 10)
    assert env.heartbeat(claimed.job_id).lease_expires_at == env.clock.now() + timedelta(seconds=LEASE)


def test_speech_flow_to_done(env):
    project = env.project_preprocessing()
    env.run(PERSONS)
    assert project.status == ProjectStatus.AWAITING_PROTAGONIST
    assert [p.thumbnail_name for p in project.persons] == ["persons/p1.jpg"]
    assert env.claim() is None  # 주인공 선택 전에는 다음 작업이 없다

    project.select_protagonist(["p1"], True, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.ANALYZE, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run({"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "hi"}]})
    assert project.status == ProjectStatus.AWAITING_TRANSCRIPT_REVIEW
    assert env.claim() is None

    project.confirm_transcript({}, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PLAN, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run(SHORTS)
    assert project.status == ProjectStatus.RENDERING
    assert [(s.short_id, s.index) for s in project.shorts] == [("a", 0), ("b", 1)]

    render = env.claim()
    assert render.kind == "render"
    assert render.payload == {
        "protagonist_person_ids": ["p1"], "protagonist_track_ids": [],
        "blur_enabled": True,
        "shorts": [
            {"short_id": "a", "index": 0, "title": "A", "style": "highlight", "start": 0, "end": 5,
             "edl": Edl.model_validate(EDL_A).model_dump()},
            {"short_id": "b", "index": 1, "title": "B", "style": "full_subtitle", "start": 5, "end": 9,
             "edl": Edl.model_validate(EDL_B).model_dump()},
        ],
    }
    env.complete(render.job_id, OUTPUTS)
    assert project.status == ProjectStatus.DONE
    assert all(j.status == JobStatus.SUCCEEDED for j in env.jobs.for_project(project.id))


def test_silent_analysis_creates_plan_job(env):
    project = env.project_preprocessing()
    env.run({"media_kind": "silent", "persons": []})
    project.select_protagonist([], False, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.ANALYZE, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run({})  # transcript 기본값은 빈 목록
    assert project.status == ProjectStatus.PLANNING
    plan = env.claim()
    assert plan.kind == "plan" and plan.payload == {"media_kind": "silent", "transcript": [],
                                                    "end_card": {"channel_name": None, "video_url": None},
                                                    "protagonist_person_ids": [], "protagonist_track_ids": [], "reframe_enabled": True}


def test_silent_plan_payload_has_prompt(env):
    project = env.project_preprocessing(prompt="사람 나오는 장면 위주로")
    env.run({"media_kind": "silent", "persons": []})
    project.select_protagonist([], False, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.ANALYZE, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run({})
    plan = env.claim()
    assert plan.kind == "plan" and plan.payload["prompt"] == "사람 나오는 장면 위주로"
    assert plan.payload["media_kind"] == "silent"


NOTE = {"status": "partial", "note": "숏폼은 2개 이상이라 2개로 만들었어요"}


def _plan_with(env, result):
    project, claimed = to_stage(env, JobKind.PLAN)
    env.complete(claimed.job_id, result)
    return project


def test_plan_complete_stores_prompt_note(env):
    project = _plan_with(env, {**SHORTS, "prompt_note": NOTE})
    assert project.status == ProjectStatus.RENDERING
    assert project.prompt_note == PromptNote(PromptNoteStatus.PARTIAL, NOTE["note"])


@pytest.mark.parametrize("bad", [
    {**NOTE, "status": "done"}, {**NOTE, "note": ""}, {**NOTE, "note": "   "}, {**NOTE, "note": "가" * 201},
    {**NOTE, "note": "비밀\x00"}, {"status": "followed"}, {**NOTE, "secret_key_name": 1}, "노트", None,
])
def test_plan_complete_drops_invalid_prompt_note(env, bad, caplog):
    with caplog.at_level(logging.WARNING):
        project = _plan_with(env, {**SHORTS, "prompt_note": bad})
    assert project.status == ProjectStatus.RENDERING  # 노트 때문에 작업이 실패하지 않는다
    assert project.prompt_note is None
    assert all(j.status == JobStatus.SUCCEEDED for j in env.jobs.for_project(project.id) if j.kind == JobKind.PLAN)
    if bad is not None:
        assert "prompt_note" in caplog.text
    # 받은 원문과 모르는 키 이름은 로그에 남기지 않는다
    for raw in ("숏폼은 2개", "가" * 201, "비밀", "secret_key_name", "노트", "done"):
        assert raw not in caplog.text


def test_plan_complete_without_prompt_note(env):
    project = _plan_with(env, SHORTS)
    assert project.status == ProjectStatus.RENDERING and project.prompt_note is None


def test_plan_retry_overwrites_prompt_note(env):
    project = _plan_with(env, {**SHORTS, "prompt_note": NOTE})
    project.fail(FailureCode.JOB_FAILED, JobKind.PLAN, env.clock.now())
    project.retry(env.clock.now(), SETTINGS.max_project_retries)
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PLAN, payload={},
                             max_attempts=2, now=env.clock.now()))
    plan = env.claim(kinds=["plan"])
    env.complete(plan.job_id, {**SHORTS, "prompt_note": {"status": "followed", "note": "웃음이 터지는 대목을 골랐어요"}})
    assert project.prompt_note == PromptNote(PromptNoteStatus.FOLLOWED, "웃음이 터지는 대목을 골랐어요")


def test_complete_requires_ownership(env):
    env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(LeaseLost):
        env.complete(claimed.job_id, PERSONS, worker_id="w2")
    env.clock.advance(LEASE)
    env.claim("w2")  # 만료 후 다른 작업자가 가져갔다
    with pytest.raises(LeaseLost):
        env.complete(claimed.job_id, PERSONS)
    with pytest.raises(JobNotFound):
        env.complete(uuid4(), PERSONS)


def test_complete_after_lease_expired_but_not_reclaimed(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.clock.advance(LEASE + 10)
    env.complete(claimed.job_id, PERSONS)
    assert project.status == ProjectStatus.AWAITING_PROTAGONIST


def test_complete_resend_by_same_worker_is_noop(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.complete(claimed.job_id, PERSONS)
    job = env.jobs.get(claimed.job_id)
    updated = (project.updated_at, job.updated_at)
    env.clock.advance(5)
    env.complete(claimed.job_id, PERSONS)  # 응답을 못 받은 작업자의 재전송
    assert (project.updated_at, job.updated_at) == updated
    assert project.status == ProjectStatus.AWAITING_PROTAGONIST
    with pytest.raises(LeaseLost, match="succeeded"):
        env.complete(claimed.job_id, PERSONS, worker_id="w2")


def test_complete_preprocess_requires_uploaded_thumbnails(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    result = {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "persons/p1.jpg"},
                                                  {"person_id": "p2", "thumbnail_name": "persons/p2.jpg"}]}
    env.storage.sizes[project.artifact_key("persons/p1.jpg")] = 1
    with pytest.raises(InvalidJobResult, match="persons/p2.jpg"):
        env.complete(claimed.job_id, result, upload=False)
    assert project.status == ProjectStatus.PREPROCESSING
    assert env.jobs.get(claimed.job_id).status == JobStatus.RUNNING


def tracked_result(*persons):
    """persons: (person_id, [(track_id, 썸네일 있음)])."""
    return {"media_kind": "speech", "persons": [
        {"person_id": pid, "thumbnail_name": f"persons/{pid}.jpg",
         "tracks": [{"track_id": tid, "thumbnail_name": f"tracks/{tid}.jpg" if thumb else None} for tid, thumb in tracks]}
        for pid, tracks in persons]}


def test_complete_preprocess_keeps_person_tracks(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.complete(claimed.job_id, tracked_result(("p1", [("t1", True), ("t3", False)]), ("p2", [("t2", True)])))
    assert project.status == ProjectStatus.AWAITING_PROTAGONIST
    assert project.tracks_of("p1") == (PersonTrack("t1", "tracks/t1.jpg"), PersonTrack("t3", None))
    assert project.tracks_of("p2") == (PersonTrack("t2", "tracks/t2.jpg"),)


def test_complete_preprocess_requires_uploaded_track_thumbnails(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    result = tracked_result(("p1", [("t1", True), ("t2", True)]))
    for name in ("persons/p1.jpg", "tracks/t1.jpg"):
        env.storage.sizes[project.artifact_key(name)] = 1
    with pytest.raises(InvalidJobResult, match="tracks/t2.jpg"):
        env.complete(claimed.job_id, result, upload=False)
    assert project.status == ProjectStatus.PREPROCESSING


@pytest.mark.parametrize(
    "result",
    [
        tracked_result(("p1", [("t1", True)]), ("p2", [("t1", True)])),  # 인물을 건너 겹치는 track_id
        {**tracked_result(("p1", [("t1", True)])), "persons": [  # 한 인물만 트랙 목록이 있다
            tracked_result(("p1", [("t1", True)]))["persons"][0], {"person_id": "p2", "thumbnail_name": "p2.jpg"}]},
        tracked_result(("p1", [("t1", False)])),  # 썸네일 있는 트랙이 없다
        tracked_result(("p1", [])),
        tracked_result(("p1", [("", True)])),
        tracked_result(("p1", [("t" * 101, True)])),
        {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg",
                                              "tracks": [{"track_id": "t1", "thumbnail_name": "../x.jpg"}]}]},
        {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg",
                                              "tracks": [{"track_id": "t1", "thumbnail_name": "x.jpg", "x": 1}]}]},
        {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg",
                                              "tracks": [{"track_id": "t1"}]}]},  # thumbnail_name은 null이라도 적는다
        tracked_result(("p1", [(f"t{i}", True) for i in range(41)])),  # 트랙 썸네일 40장 초과
        tracked_result(("p1", [("t0", True)] + [(f"t{i}", False) for i in range(1, 2001)])),  # 트랙 2000개 초과
    ],
)
def test_malformed_preprocess_tracks(env, result):
    project = env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(InvalidJobResult):
        env.complete(claimed.job_id, result)
    assert project.status == ProjectStatus.PREPROCESSING


@pytest.mark.parametrize(
    "result",
    [
        {},
        {"media_kind": "loud", "persons": []},
        {"media_kind": "speech", "persons": [{"person_id": "p1"}]},
        {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "../x.jpg"}]},
        {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "/x.jpg"}]},
        {"media_kind": "speech", "persons": [{"person_id": "", "thumbnail_name": "x.jpg"}]},
        {"media_kind": "speech", "persons": [{"person_id": "p\x00", "thumbnail_name": "x.jpg"}]},
        {"media_kind": "speech", "persons": [{"person_id": "p" * 101, "thumbnail_name": "x.jpg"}]},
        {"media_kind": "speech", "persons": [{**PERSONS["persons"][0], "extra": 1}]},
        {**PERSONS, "extra": 1},
    ],
)
def test_malformed_preprocess_result(env, result):
    project = env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(InvalidJobResult):
        env.complete(claimed.job_id, result)
    assert project.status == ProjectStatus.PREPROCESSING
    assert env.jobs.get(claimed.job_id).status == JobStatus.RUNNING


def to_stage(env, kind: JobKind):
    project = env.project_preprocessing()
    env.run(PERSONS)
    project.select_protagonist(["p1"], True, env.clock.now())
    if kind == JobKind.PLAN:
        project.record_analysis([], env.clock.now())
        project.confirm_transcript({}, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=kind, payload={},
                             max_attempts=2, now=env.clock.now()))
    return project, env.claim()


@pytest.mark.parametrize(
    "kind,result",
    [
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 2, "end": 1, "text": "x"}]}),
        (JobKind.ANALYZE, {"transcript": "nope"}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "style": "weird"}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "start": 5}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": "x"}]}),
        # NUL 문자
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "a\x00"}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "title": "a\x00"}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {**EDL_A, "filter": "a\x00"}}]}),
        # 길이 제한
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s" * 101, "start": 0, "end": 1, "text": "x"}]}),
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x" * 2001}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "short_id": "a" * 101}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "title": "t" * 201}]}),
        # 유한하지 않은 수
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": float("inf"), "text": "x"}]}),
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": "inf", "text": "x"}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "end": float("inf")}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {**EDL_A, "cuts": [{"start": 0, "end": float("nan")}]}}]}),
        # EDL
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {}}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {**EDL_A, "zoom": 1}}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {**EDL_A, "cuts": [{"start": 4, "end": 6}]}}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][1], "edl": {**EDL_B, "cuts": [{"start": 4, "end": 6}]}}]}),
        # 개수·길이
        (JobKind.PLAN, {"shorts": []}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "end": 180.5,
                                    "edl": {**EDL_A, "cuts": [{"start": 0, "end": 180.5}]}}]}),  # 컷 합 180.5초
        # 알 수 없는 키
        (JobKind.ANALYZE, {"segments": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x"}]}),
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x", "speaker": 1}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "extra": 1}]}),
    ],
)
def test_malformed_results(env, kind, result):
    _, claimed = to_stage(env, kind)
    with pytest.raises(InvalidJobResult):
        env.complete(claimed.job_id, result)


def test_plan_limits_come_from_settings(env):
    _, claimed = to_stage(env, JobKind.PLAN)
    tight = SETTINGS.model_copy(update={"max_shorts": 1, "max_short_seconds": 4})
    tight3 = SETTINGS.model_copy(update={"max_shorts": 1, "max_short_seconds": 3})
    with pytest.raises(InvalidJobResult):
        env.complete(claimed.job_id, SHORTS, settings=tight)  # 숏폼 2개
    with pytest.raises(InvalidJobResult):
        env.complete(claimed.job_id, {"shorts": SHORTS["shorts"][1:]}, settings=tight3)  # 컷 합 4초
    env.complete(claimed.job_id, {"shorts": SHORTS["shorts"][1:]}, settings=tight)  # 컷 합 4초 하나


def test_plan_limit_is_output_length_not_source_span(env):
    # 원본 곳곳의 장면을 이어 붙인 숏폼: start~end는 100초지만 컷 합은 4초다
    _, claimed = to_stage(env, JobKind.PLAN)
    tight = SETTINGS.model_copy(update={"max_short_seconds": 4})
    montage = {"short_id": "m", "title": "M", "style": "highlight", "start": 0, "end": 100,
               "edl": {"version": 1, "cuts": [{"start": 0, "end": 2}, {"start": 98, "end": 100}]}}
    env.complete(claimed.job_id, {"shorts": [montage]}, settings=tight)


def test_plan_limit_defaults():
    defaults = EditingSettings(max_upload_bytes=1, presign_expires_seconds=1, job_lease_seconds=1,
                               job_max_attempts=1)
    assert (defaults.max_shorts, defaults.max_short_seconds, defaults.retry_backoff_seconds) == (5, 180, 30)


def test_complete_render_requires_uploaded_outputs(env):
    project = env.project_preprocessing()
    env.run(PERSONS)
    project.select_protagonist(["p1"], True, env.clock.now())
    project.record_analysis([], env.clock.now())
    project.confirm_transcript({}, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PLAN, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run(SHORTS)
    render = env.claim()
    env.storage.sizes[project.artifact_key("out/b.mp4")] = 1
    with pytest.raises(InvalidJobResult, match="out/a.mp4"):
        env.complete(render.job_id, OUTPUTS, upload=False)
    assert project.status == ProjectStatus.RENDERING


def test_malformed_render_result(env):
    project = env.project_preprocessing()
    env.run(PERSONS)
    project.select_protagonist(["p1"], True, env.clock.now())
    project.record_analysis([], env.clock.now())
    project.confirm_transcript({}, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PLAN, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run(SHORTS)
    render = env.claim()
    with pytest.raises(InvalidJobResult):
        env.complete(render.job_id, {"outputs": [{"short_id": "a", "output_name": "../a.mp4"}]})
    with pytest.raises(InvalidJobResult):
        env.complete(render.job_id, {"outputs": [OUTPUTS["outputs"][0], OUTPUTS["outputs"][0],
                                                 OUTPUTS["outputs"][1]]})
    with pytest.raises(InvalidJobResult):
        env.complete(render.job_id, {"outputs": [OUTPUTS["outputs"][0]]})
    with pytest.raises(InvalidJobResult):
        env.complete(render.job_id, {**OUTPUTS, "extra": 1})
    with pytest.raises(InvalidJobResult):
        env.complete(render.job_id, {"outputs": [{**OUTPUTS["outputs"][0], "extra": 1}, OUTPUTS["outputs"][1]]})
    assert project.status == ProjectStatus.RENDERING


def test_claim_fails_jobs_left_in_queue_past_timeout(env):
    stale = env.project_preprocessing()
    env.clock.advance(SETTINGS.job_queue_timeout_seconds)
    fresh = env.project_preprocessing()
    claimed = env.claim()
    assert claimed.project_id == fresh.id  # 기한을 넘긴 작업은 받지 않고 실패로 정리한다
    assert stale.status == ProjectStatus.FAILED and stale.failure_code == FailureCode.WORKER_UNAVAILABLE
    assert stale.failed_stage == JobKind.PREPROCESS


def test_claim_keeps_jobs_past_timeout_while_worker_is_alive(env):
    """최근 worker_alive_seconds 안에 claim이 있었으면 대기 기한을 넘긴 작업도 실패시키지 않고 차례대로 준다."""
    first = env.project_preprocessing()
    second = env.project_preprocessing()
    env.clock.advance(SETTINGS.job_queue_timeout_seconds - SETTINGS.worker_alive_seconds + 1)
    claimed = env.claim()
    assert claimed.project_id == first.id
    env.jobs.get(claimed.job_id).succeed("w1", env.clock.now())
    env.clock.advance(SETTINGS.worker_alive_seconds - 1)  # 두 번째 작업은 기한을 넘겼다
    assert env.claim().project_id == second.id
    assert second.status == ProjectStatus.PREPROCESSING


def test_worker_status_reports_last_claim_time(env):
    from apps.editing.app.use_cases.worker_use_cases import GetWorkerStatusService
    assert GetWorkerStatusService(env.jobs).execute().last_claimed_at is None
    env.project_preprocessing()
    env.clock.advance(5)
    env.claim()
    assert GetWorkerStatusService(env.jobs).execute().last_claimed_at == T0 + timedelta(seconds=5)


def render_claimed(env):
    """plan이 끝나 render 작업을 받은 상태. (프로젝트, 받은 render 작업)."""
    project = env.project_preprocessing()
    env.run(PERSONS)
    project.select_protagonist(["p1"], True, env.clock.now())
    project.record_analysis([], env.clock.now())
    project.confirm_transcript({}, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PLAN, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run(SHORTS)
    return project, env.claim()


def test_render_outputs_must_match_payload_short_ids_exactly(env):
    project, render = render_claimed(env)
    extra = {"outputs": [*OUTPUTS["outputs"], {"short_id": "c", "output_name": "out/c.mp4"}]}
    with pytest.raises(InvalidJobResult, match="기대"):
        env.complete(render.job_id, extra)
    with pytest.raises(InvalidJobResult, match="기대"):
        env.complete(render.job_id, {"outputs": [OUTPUTS["outputs"][1]]})
    assert project.status == ProjectStatus.RENDERING
    env.complete(render.job_id, OUTPUTS)
    assert project.status == ProjectStatus.DONE


def test_rerender_outputs_must_be_only_the_edited_short(env):
    project, render = render_claimed(env)
    env.complete(render.job_id, OUTPUTS)
    edited = project.edit_hook_title("b", "새 제목", env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.RENDER,
                             payload={"shorts": [{"short_id": "b", "edl": dict(edited.edl)}]}, max_attempts=2,
                             now=env.clock.now()))
    env.clock.advance(1)
    rerender = env.claim()
    with pytest.raises(InvalidJobResult, match="기대"):  # payload에 없는 a까지 보내면 거부한다
        env.complete(rerender.job_id, OUTPUTS)
    env.complete(rerender.job_id, {"outputs": [OUTPUTS["outputs"][1]]})
    assert project.status == ProjectStatus.DONE
    assert project.shorts[1].edl["hook_title"] == "새 제목"  # 결과가 온 뒤에 반영한다


def test_style_rerender_applies_new_style_after_result(env):
    project, render = render_claimed(env)
    env.complete(render.job_id, OUTPUTS)
    edited = project.edit_subtitle_style("b", SubtitleStyle.HIGHLIGHT, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.RENDER,
                             payload={"shorts": [{"short_id": "b", "style": edited.style.value,
                                                  "edl": dict(edited.edl)}]},
                             max_attempts=2, now=env.clock.now()))
    env.clock.advance(1)
    rerender = env.claim()
    assert project.shorts[1].style == SubtitleStyle.FULL_SUBTITLE
    env.complete(rerender.job_id, {"outputs": [OUTPUTS["outputs"][1]]})
    assert project.status == ProjectStatus.DONE
    assert [s.style for s in project.shorts] == [SubtitleStyle.HIGHLIGHT, SubtitleStyle.HIGHLIGHT]


def test_video_render_rejects_duration(env):
    project, render = render_claimed(env)
    with_duration = {"outputs": [{**OUTPUTS["outputs"][0], "duration": 3.0}, OUTPUTS["outputs"][1]]}
    with pytest.raises(InvalidJobResult, match="duration"):
        env.complete(render.job_id, with_duration)
    assert project.status == ProjectStatus.RENDERING


def test_complete_in_wrong_project_state(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    project.fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, env.clock.now())
    with pytest.raises(InvalidStateTransition):
        env.complete(claimed.job_id, PERSONS)


def test_fail_retryable_requeues_after_backoff(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.fail(claimed.job_id, retryable=True)
    job = env.jobs.get(claimed.job_id)
    assert job.status == JobStatus.QUEUED and job.last_error == "/srv/x.py boom"
    assert job.available_at == env.clock.now() + timedelta(seconds=SETTINGS.retry_backoff_seconds)
    assert project.status == ProjectStatus.PREPROCESSING
    assert env.claim("w2") is None
    env.clock.advance(SETTINGS.retry_backoff_seconds)
    assert env.claim("w2").attempt == 2


def test_fail_exhausted_fails_project(env):
    project = env.project_preprocessing()
    env.fail(env.claim().job_id, retryable=True)
    env.clock.advance(SETTINGS.retry_backoff_seconds)
    second = env.claim()
    env.fail(second.job_id, retryable=True)
    assert env.jobs.get(second.job_id).status == JobStatus.FAILED
    assert project.status == ProjectStatus.FAILED
    assert project.failure_code == FailureCode.JOB_FAILED and project.failed_stage == JobKind.PREPROCESS
    assert project.failure_reason == "preprocess 단계 처리에 실패했습니다"  # 작업자 오류 원문은 숨긴다


def test_fail_not_retryable_fails_project(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(LeaseLost):
        env.fail(claimed.job_id, retryable=False, worker_id="w2")
    env.fail(claimed.job_id, retryable=False)
    assert project.status == ProjectStatus.FAILED


def test_fail_with_reason_fails_project_with_that_code_without_retry(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    FailJobService(env.projects, env.jobs, env.clock, SETTINGS).execute(FailJobCommand(
        job_id=claimed.job_id, worker_id="w1", error="원본 4000초", retryable=True, reason="source_too_long"))
    assert env.jobs.get(claimed.job_id).status == JobStatus.FAILED  # retryable이어도 사유가 있으면 재시도하지 않는다
    assert project.status == ProjectStatus.FAILED and project.failure_code == FailureCode.SOURCE_TOO_LONG
    assert project.failure_reason == "영상이 너무 길어요. 60분 이하 영상을 올려 주세요"
    assert project.retries_left(SETTINGS.max_project_retries) == 0
    with pytest.raises(InvalidStateTransition):
        project.retry(env.clock.now(), SETTINGS.max_project_retries)


def urls(env, job_id, put=(), get=(), worker_id="w1"):
    service = IssueArtifactUrlsService(env.projects, env.jobs, env.storage, SETTINGS)
    return service.execute(ArtifactUrlsCommand(job_id=job_id, worker_id=worker_id, put=list(put), get=list(get)))


def test_issue_artifact_urls(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    dto = urls(env, claimed.job_id, put=["persons/p1.jpg"], get=["persons/p0.jpg"])
    base = f"projects/{project.id}/artifacts"
    assert dto.put == {"persons/p1.jpg": f"https://fake/put/{base}/persons/p1.jpg"}
    assert dto.get == {"persons/p0.jpg": f"https://fake/get/{base}/persons/p0.jpg"}
    assert env.storage.put_content_types[f"{base}/persons/p1.jpg"] is None


@pytest.mark.parametrize("name", ["../source", "/etc/passwd", "a/../../b", ""])
def test_issue_artifact_urls_rejects_bad_names(env, name):
    env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(InvalidArtifactName):
        urls(env, claimed.job_id, put=[name])


def test_issue_artifact_urls_requires_running_owned_job(env):
    env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(LeaseLost):
        urls(env, claimed.job_id, put=["a"], worker_id="w2")
    env.complete(claimed.job_id, PERSONS)
    with pytest.raises(LeaseLost):
        urls(env, claimed.job_id, put=["a"])


def test_artifact_urls_command_limit():
    with pytest.raises(ValueError):
        ArtifactUrlsCommand(job_id=uuid4(), worker_id="w", put=["a"] * 30, get=["b"] * 21)


def test_worker_use_cases_lock_what_they_mutate(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.heartbeat(claimed.job_id)
    assert env.jobs.locked == {claimed.job_id}

    env.jobs.locked.clear()
    env.complete(claimed.job_id, PERSONS)
    assert env.jobs.locked == {claimed.job_id} and env.projects.locked == {project.id}

    other = env.project_preprocessing()
    second = env.claim()
    env.jobs.locked.clear()
    env.projects.locked.clear()
    env.fail(second.job_id, retryable=False)
    assert env.jobs.locked == {second.job_id} and env.projects.locked == {other.id}


def test_fail_job_when_project_already_failed_keeps_project(env):
    """프로젝트가 먼저 실패했어도 작업 실패 보고는 막히지 않고 프로젝트 실패 정보는 그대로다."""
    project = env.project_preprocessing()
    claimed = env.claim()
    project.fail(FailureCode.LEASE_EXPIRED, JobKind.PREPROCESS, env.clock.now())
    env.fail(claimed.job_id, retryable=False)
    assert env.jobs.get(claimed.job_id).status == JobStatus.FAILED
    assert project.failure_code == FailureCode.LEASE_EXPIRED
