"""작업자 유스케이스 테스트."""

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
)
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus, ProjectStatus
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
SHORTS = {"shorts": [
    {"short_id": "a", "title": "A", "style": "highlight", "start": 0, "end": 5, "edl": {"cuts": [[0, 5]]}},
    {"short_id": "b", "title": "B", "style": "full_subtitle", "start": 5, "end": 9, "edl": {}},
]}
OUTPUTS = {"outputs": [{"short_id": "a", "output_name": "out/a.mp4"}, {"short_id": "b", "output_name": "out/b.mp4"}]}


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.jobs = InMemoryJobRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def project_preprocessing(self) -> Project:
        """업로드가 끝나 preprocess 작업이 대기 중인 프로젝트."""
        project = Project.create(project_id=uuid4(), filename="a.mp4", content_type="video/mp4",
                                 size_bytes=10, max_size_bytes=100, now=self.clock.now())
        project.mark_uploaded(10, self.clock.now())
        project.start_preprocessing(self.clock.now())
        self.projects.add(project)
        self.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.PREPROCESS,
                                  payload={}, max_attempts=SETTINGS.job_max_attempts, now=self.clock.now()))
        return project

    def claim(self, worker_id="w1", kinds=None):
        service = ClaimJobService(self.projects, self.jobs, self.storage, self.clock, SETTINGS)
        return service.execute(ClaimJobCommand(worker_id=worker_id, kinds=kinds))

    def complete(self, job_id, result, worker_id="w1"):
        service = CompleteJobService(self.projects, self.jobs, self.clock, SETTINGS)
        service.execute(CompleteJobCommand(job_id=job_id, worker_id=worker_id, result=result))

    def fail(self, job_id, retryable, worker_id="w1"):
        service = FailJobService(self.projects, self.jobs, self.clock)
        service.execute(FailJobCommand(job_id=job_id, worker_id=worker_id, error="boom", retryable=retryable))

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
    assert project.failure_reason == "preprocess 작업 실패: lease expired"


def test_heartbeat(env):
    env.project_preprocessing()
    claimed = env.claim()
    env.clock.advance(30)
    service = HeartbeatJobService(env.jobs, env.clock, SETTINGS)
    lease = service.execute(JobWorkerCommand(job_id=claimed.job_id, worker_id="w1"))
    assert lease.lease_expires_at == env.clock.now() + timedelta(seconds=LEASE)
    with pytest.raises(LeaseLost):
        service.execute(JobWorkerCommand(job_id=claimed.job_id, worker_id="w2"))
    with pytest.raises(JobNotFound):
        service.execute(JobWorkerCommand(job_id=uuid4(), worker_id="w1"))


def test_speech_flow_to_done(env):
    project = env.project_preprocessing()
    env.run(PERSONS)
    assert project.status == ProjectStatus.AWAITING_PROTAGONIST
    assert [p.thumbnail_name for p in project.persons] == ["persons/p1.jpg"]
    assert env.claim() is None  # 주인공 선택 전에는 다음 작업이 없다

    project.select_protagonist("p1", True, env.clock.now())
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
        "protagonist_person_id": "p1",
        "blur_enabled": True,
        "shorts": [
            {"short_id": "a", "index": 0, "title": "A", "style": "highlight", "start": 0, "end": 5,
             "edl": {"cuts": [[0, 5]]}},
            {"short_id": "b", "index": 1, "title": "B", "style": "full_subtitle", "start": 5, "end": 9,
             "edl": {}},
        ],
    }
    env.complete(render.job_id, OUTPUTS)
    assert project.status == ProjectStatus.DONE
    assert all(j.status == JobStatus.SUCCEEDED for j in env.jobs.for_project(project.id))


def test_silent_analysis_creates_plan_job(env):
    project = env.project_preprocessing()
    env.run({"media_kind": "silent", "persons": []})
    project.select_protagonist(None, False, env.clock.now())
    env.jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=JobKind.ANALYZE, payload={},
                             max_attempts=2, now=env.clock.now()))
    env.run({})  # transcript 기본값은 빈 목록
    assert project.status == ProjectStatus.PLANNING
    plan = env.claim()
    assert plan.kind == "plan" and plan.payload == {"media_kind": "silent", "transcript": []}


def test_complete_requires_ownership(env):
    env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(LeaseLost):
        env.complete(claimed.job_id, PERSONS, worker_id="w2")
    env.clock.advance(LEASE)
    with pytest.raises(LeaseLost):
        env.complete(claimed.job_id, PERSONS)
    with pytest.raises(JobNotFound):
        env.complete(uuid4(), PERSONS)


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
    project.select_protagonist("p1", True, env.clock.now())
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
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {"t": "a\x00"}}]}),
        # 길이 제한
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s" * 101, "start": 0, "end": 1, "text": "x"}]}),
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x" * 2001}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "short_id": "a" * 101}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "title": "t" * 201}]}),
        # 유한하지 않은 수
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": float("inf"), "text": "x"}]}),
        (JobKind.ANALYZE, {"transcript": [{"segment_id": "s1", "start": 0, "end": "inf", "text": "x"}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "end": float("inf")}]}),
        (JobKind.PLAN, {"shorts": [{**SHORTS["shorts"][0], "edl": {"cuts": [[0, float("nan")]]}}]}),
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


def test_malformed_render_result(env):
    project = env.project_preprocessing()
    env.run(PERSONS)
    project.select_protagonist("p1", True, env.clock.now())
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


def test_complete_in_wrong_project_state(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    project.fail("cancelled", env.clock.now())
    with pytest.raises(InvalidStateTransition):
        env.complete(claimed.job_id, PERSONS)


def test_fail_retryable_requeues(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    env.fail(claimed.job_id, retryable=True)
    job = env.jobs.get(claimed.job_id)
    assert job.status == JobStatus.QUEUED and job.last_error == "boom"
    assert project.status == ProjectStatus.PREPROCESSING
    assert env.claim("w2").attempt == 2


def test_fail_exhausted_fails_project(env):
    project = env.project_preprocessing()
    env.fail(env.claim().job_id, retryable=True)
    second = env.claim()
    env.fail(second.job_id, retryable=True)
    assert env.jobs.get(second.job_id).status == JobStatus.FAILED
    assert project.status == ProjectStatus.FAILED
    assert project.failure_reason == "preprocess 작업 실패: boom"


def test_fail_not_retryable_fails_project(env):
    project = env.project_preprocessing()
    claimed = env.claim()
    with pytest.raises(LeaseLost):
        env.fail(claimed.job_id, retryable=False, worker_id="w2")
    env.fail(claimed.job_id, retryable=False)
    assert project.status == ProjectStatus.FAILED


def urls(env, job_id, put=(), get=(), worker_id="w1"):
    service = IssueArtifactUrlsService(env.projects, env.jobs, env.storage, env.clock, SETTINGS)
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
    HeartbeatJobService(env.jobs, env.clock, SETTINGS).execute(JobWorkerCommand(job_id=claimed.job_id, worker_id="w1"))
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
