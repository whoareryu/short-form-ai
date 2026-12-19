"""저장소와 작업 큐 테스트."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import threading

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import Stubber
from psycopg.errors import LockNotAvailable
from sqlalchemy import delete, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.clock.system_clock import SystemClock
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.adapter.outbound.orms.project_orm import ProjectOrm
from apps.editing.adapter.outbound.repositories.sqlalchemy_job_repository import SqlAlchemyJobRepository
from apps.editing.adapter.outbound.repositories.sqlalchemy_project_repository import (
    SqlAlchemyProjectRepository,
)
from apps.editing.adapter.outbound.storage.r2_object_storage import R2ObjectStorage, create_r2_client
from apps.editing.app.use_cases.project_use_cases import CompleteUploadService, GetProjectService
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import StorageUnavailable, TooManyActiveProjects
from apps.editing.domain.value_objects.end_card import EndCard
from apps.editing.domain.value_objects.person import Person, PersonTrack
from apps.editing.domain.value_objects.photo import Photo
from apps.editing.domain.value_objects.prompt_note import PromptNote, PromptNoteStatus
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import (
    FailureCode,
    JobKind,
    JobStatus,
    MediaKind,
    ProjectKind,
    ProjectStatus,
    SubtitleStyle,
)
from apps.editing.domain.value_objects.transcript import TranscriptSegment
from tests.pure.editing.fakes import SETTINGS, FakeObjectStorage, FixedClock

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _project() -> Project:
    return Project.create(
        project_id=uuid4(), owner_id=uuid4(), filename="a.mp4", content_type="video/mp4", size_bytes=10, max_size_bytes=100, now=T0
    )


def _job(kind=JobKind.PREPROCESS, *, created=T0, max_attempts=3, payload=None, project_id=None) -> Job:
    return Job.enqueue(
        job_id=uuid4(), project_id=project_id or uuid4(), kind=kind, payload=payload or {}, max_attempts=max_attempts, now=created
    )


def _fields(entity, names):
    return {n: getattr(entity, n) for n in names}


PROJECT_FIELDS = (
    "id filename content_type size_bytes status media_kind persons protagonist_person_ids blur_enabled "
    "transcript end_card shorts failure_code failure_reason failed_stage retry_count rerender_failed_at created_at updated_at"
).split()
JOB_FIELDS = (
    "id project_id kind status payload attempts max_attempts worker_id lease_expires_at last_error "
    "available_at created_at updated_at claimed_at"
).split()


# Project


def test_project_round_trip_through_every_state(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)

    project.mark_uploaded(10, T0)
    project.start_preprocessing(T0)
    project.record_preprocessing(MediaKind.SPEECH, [Person("p1", "persons/p1.jpg"), Person("p2", "p2.jpg"),
                                                    Person("p3", "p3.jpg")], T0)
    project.merge_persons(["p3", "p1"], T0)
    project.select_protagonist(["p2", "p1"], True, T0)
    project.record_analysis([TranscriptSegment("s1", 0, 1.5, "안녕"), TranscriptSegment("s2", 1.5, 3.0, "hi")], T0)
    project.confirm_transcript({"s1": "반가워"}, T0, end_card=EndCard("내 채널", "https://example.com/v"))
    project.record_plan(
        [
            Short("a", 0, "첫", SubtitleStyle.FULL_SUBTITLE, 0, 10.25, {"cuts": [[0, 1.5]], "zoom": 1.2}),
            Short("b", 1, "둘", SubtitleStyle.HIGHLIGHT, 5.0, 20.0, {}),
        ],
        T0,
    )
    project.record_render({"a": "shorts/a.mp4", "b": "shorts/b.mp4"}, T0 + timedelta(seconds=1))
    repo.save(project)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert _fields(loaded, PROJECT_FIELDS) == _fields(project, PROJECT_FIELDS)
    assert loaded.status == ProjectStatus.DONE
    assert isinstance(loaded.transcript[0].start, float)
    assert loaded.shorts[0].style is SubtitleStyle.FULL_SUBTITLE
    assert loaded.shorts[0].edl == {"cuts": [[0, 1.5]], "zoom": 1.2}
    assert loaded.end_card == EndCard("내 채널", "https://example.com/v")
    assert loaded.protagonist_person_ids == ("p2", "p1", "p3")
    assert loaded.persons[2] == Person("p3", "p3.jpg", merged_into="p1")


def test_split_persons_and_tracks_round_trip(db_session):
    """트랙 목록·나눈 인물(split_from)·합친 표시가 JSONB에서 그대로 돌아온다. 예전 행(트랙 없음)은 tracks가 None."""
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)
    project.mark_uploaded(10, T0)
    project.start_preprocessing(T0)
    project.record_preprocessing(MediaKind.SPEECH, [
        Person("p1", "persons/p1.jpg", tracks=(PersonTrack("t1", "tracks/t1.jpg"), PersonTrack("t2", "tracks/t2.jpg"),
                                               PersonTrack("t3"))),
        Person("p2", "persons/p2.jpg", tracks=(PersonTrack("t4", "tracks/t4.jpg"),)),
    ], T0)
    project.split_person(["t2"], T0)
    project.merge_persons(["p2", "s1"], T0)
    repo.save(project)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert loaded.persons == project.persons
    assert loaded.persons[1] == Person("s1", "tracks/t2.jpg", tracks=(PersonTrack("t2", "tracks/t2.jpg"),),
                                       split_from="p1")
    assert loaded.tracks_of("p1") == (PersonTrack("t1", "tracks/t1.jpg"), PersonTrack("t3"))
    raw = db_session.execute(select(ProjectOrm.persons).where(ProjectOrm.id == project.id)).scalar_one()
    assert raw[2] == {"person_id": "p2", "thumbnail_name": "persons/p2.jpg", "merged_into": "s1",
                      "tracks": [{"track_id": "t4", "thumbnail_name": "tracks/t4.jpg"}]}


def test_photo_project_round_trip(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = Project.create_photo(
        project_id=uuid4(),
        owner_id=uuid4(),
        prompt="신제품 홍보",
        photos=[("a.jpg", "image/jpeg", 100), ("b.png", "image/png", 200)],
        max_photo_bytes=1000,
        now=T0,
    )
    repo.add(project)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert loaded.kind is ProjectKind.PHOTO
    assert loaded.prompt == "신제품 홍보"
    assert loaded.photos == (Photo("inputs/1.jpg", "image/jpeg", 100), Photo("inputs/2.png", "image/png", 200))


def test_video_project_round_trip_keeps_video_defaults(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert (loaded.kind, loaded.prompt, loaded.photos) == (ProjectKind.VIDEO, None, ())


def test_project_prompt_note_roundtrip(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = Project.create(project_id=uuid4(), owner_id=uuid4(), filename="a.mp4", content_type="video/mp4",
                             size_bytes=10, max_size_bytes=100, now=T0, prompt="웃긴 장면만")
    repo.add(project)
    project.mark_uploaded(10, T0)
    project.start_preprocessing(T0)
    project.record_preprocessing(MediaKind.SILENT, [], T0)
    project.select_protagonist([], False, T0)
    project.record_analysis([], T0)
    note = PromptNote(PromptNoteStatus.UNMET, "웃긴 장면을 찾지 못해 평소처럼 골랐어요")
    project.record_plan([Short("a", 0, "첫", SubtitleStyle.HIGHLIGHT, 0, 5, {})], T0, prompt_note=note)
    repo.save(project)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert loaded.prompt == "웃긴 장면만" and loaded.prompt_note == note
    raw = db_session.execute(select(ProjectOrm.prompt_note).where(ProjectOrm.id == project.id)).scalar_one()
    assert raw == {"status": "unmet", "note": "웃긴 장면을 찾지 못해 평소처럼 골랐어요"}

    other = _project()  # 노트가 없는 행은 NULL
    repo.add(other)
    db_session.expunge_all()
    assert repo.get(other.id).prompt_note is None
    assert db_session.execute(select(ProjectOrm.prompt_note).where(ProjectOrm.id == other.id)).scalar_one() is None


def test_project_save_after_get_for_update_and_failure(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)

    locked = repo.get(project.id, for_update=True)
    locked.mark_uploaded(10, T0)
    locked.start_preprocessing(T0)
    locked.fail(FailureCode.LEASE_EXPIRED, JobKind.PREPROCESS, T0)
    locked.retry(T0, max_retries=3)
    locked.fail(FailureCode.LEASE_EXPIRED, JobKind.PREPROCESS, T0 + timedelta(minutes=1))
    repo.save(locked)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert _fields(loaded, PROJECT_FIELDS) == _fields(locked, PROJECT_FIELDS)
    assert loaded.failure_code is FailureCode.LEASE_EXPIRED and loaded.failed_stage is JobKind.PREPROCESS
    assert loaded.status == ProjectStatus.FAILED and loaded.retry_count == 1
    assert loaded.updated_at == T0 + timedelta(minutes=1)


def test_project_unknown_failure_code_reads_as_job_failed(db_session, caplog):
    """롤백한 예전 이미지가 새 실패 코드를 만나도 500 대신 일반 실패로 읽고 경고를 남긴다."""
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)
    db_session.flush()
    db_session.execute(update(ProjectOrm).where(ProjectOrm.id == project.id)
                       .values(status="failed", failure_code="future_code"))
    db_session.expunge_all()

    with caplog.at_level("WARNING"):
        loaded = repo.get(project.id)
    assert loaded.failure_code is FailureCode.JOB_FAILED
    assert "future_code" in caplog.text


def test_project_get_missing_returns_none(db_session):
    assert SqlAlchemyProjectRepository(db_session).get(uuid4()) is None
    assert SqlAlchemyProjectRepository(db_session).get(uuid4(), for_update=True) is None


# Job


def test_project_list_by_owner_newest_first_with_offset(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    owner = uuid4()
    made = [Project.create(project_id=uuid4(), owner_id=owner, filename=f"{i}.mp4", content_type="video/mp4",
                           size_bytes=10, max_size_bytes=100, now=T0 + timedelta(minutes=i)) for i in range(3)]
    for p in [*made, _project()]:  # _project()는 다른 소유자
        repo.add(p)
    assert [p.filename for p in repo.list_by_owner(owner, limit=2, offset=0)] == ["2.mp4", "1.mp4"]
    assert [p.filename for p in repo.list_by_owner(owner, limit=2, offset=2)] == ["0.mp4"]
    assert repo.list_by_owner(uuid4(), limit=2, offset=0) == []


def test_project_counts_for_user_limits(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    owner = uuid4()
    total_before = repo.count_active()
    made = []
    for minutes in (0, 10, 20):
        project = Project.create(project_id=uuid4(), owner_id=owner, filename="a.mp4", content_type="video/mp4",
                                 size_bytes=1, max_size_bytes=10, now=T0 + timedelta(minutes=minutes))
        repo.add(project)
        made.append(project)
    repo.add(_project())  # 다른 사용자
    assert repo.count_active_by_owner(owner) == 0  # 업로드 대기는 세지 않는다
    for p in made:
        p.mark_uploaded(1, T0)
        p.start_preprocessing(T0)
    made[0].fail(FailureCode.JOB_FAILED, JobKind.PREPROCESS, T0)
    made[1].record_preprocessing(MediaKind.SPEECH, [], T0)  # 사용자 선택 대기
    for p in made:
        repo.save(p)
    assert repo.count_active_by_owner(owner) == 1  # preprocessing 하나만 센다
    assert repo.count_active() == total_before + 1  # 서비스 전체도 같은 상태만 센다
    assert repo.count_created_by_owner_since(owner, T0 + timedelta(minutes=10)) == 2  # 같은 시각 포함
    assert repo.count_created_by_owner_since(owner, T0) == 3
    assert repo.count_active_by_owner(uuid4()) == 0


def test_job_round_trip_and_save(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    job = _job(JobKind.ANALYZE, payload={"media_kind": "speech", "blur_enabled": True, "x": 1.5})
    repo.add(job)
    db_session.expunge_all()
    assert _fields(repo.get(job.id), JOB_FIELDS) == _fields(job, JOB_FIELDS)

    locked = repo.get(job.id, for_update=True)
    locked.claim("w1", T0, 60)
    locked.fail("w1", "oops", True, T0 + timedelta(seconds=1), backoff_seconds=30)
    repo.save(locked)
    db_session.expunge_all()

    loaded = repo.get(job.id)
    assert _fields(loaded, JOB_FIELDS) == _fields(locked, JOB_FIELDS)
    assert (loaded.status, loaded.attempts, loaded.last_error) == (JobStatus.QUEUED, 1, "oops")
    assert loaded.available_at == T0 + timedelta(seconds=31)
    assert repo.get(uuid4()) is None


def test_next_claimable_waits_for_available_at_and_orders_by_it(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    backed_off = _job(created=T0)
    fresh = _job(created=T0 + timedelta(seconds=5))
    repo.add(backed_off)
    backed_off.claim("w", T0, 60)
    backed_off.fail("w", "oops", True, T0, backoff_seconds=30)  # T0+30부터
    repo.save(backed_off)

    assert repo.next_claimable(T0 + timedelta(seconds=10), None) is None
    repo.add(fresh)
    assert repo.next_claimable(T0 + timedelta(seconds=10), None).id == fresh.id
    # backed_off가 먼저 만들어졌어도 available_at이 이른 fresh가 먼저다
    assert repo.next_claimable(T0 + timedelta(seconds=30), None).id == fresh.id


def test_latest_and_expired_exhausted_for_project(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    pid = uuid4()
    old = _job(JobKind.ANALYZE, created=T0, project_id=pid, max_attempts=1)
    new = _job(JobKind.ANALYZE, created=T0 + timedelta(seconds=1), project_id=pid)
    other_kind = _job(JobKind.PLAN, created=T0 + timedelta(seconds=2), project_id=pid)
    for job in (old, new, other_kind, _job(JobKind.ANALYZE, created=T0 + timedelta(seconds=3))):
        repo.add(job)
    assert repo.latest_for_project(pid, JobKind.ANALYZE).id == new.id
    assert repo.latest_for_project(pid, JobKind.RENDER) is None

    expired = T0 + timedelta(seconds=60)
    assert repo.expired_exhausted_for_project(pid, expired) is None  # running 작업이 없다
    old.claim("w", T0, 60)
    repo.save(old)
    assert repo.expired_exhausted_for_project(pid, T0 + timedelta(seconds=59)) is None  # 리스가 남았다
    assert repo.expired_exhausted_for_project(pid, expired).id == old.id
    assert repo.expired_exhausted_for_project(uuid4(), expired) is None

    new.claim("w", T0 + timedelta(seconds=1), 60)  # 시도가 남은 더 최근 running 작업이 있으면 그것만 본다
    repo.save(new)
    assert repo.expired_exhausted_for_project(pid, expired) is None


def test_queue_timed_out_and_last_claimed_at(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    pid = uuid4()
    old = _job(created=T0, project_id=pid)
    new = _job(created=T0 + timedelta(seconds=10), project_id=pid)
    for job in (old, new):
        repo.add(job)
    timeout = 100
    assert repo.queue_timed_out_for_project(pid, T0 + timedelta(seconds=99), timeout) is None  # 기한 전
    found = repo.queue_timed_out(T0 + timedelta(seconds=100), timeout)
    assert old.id in {j.id for j in found} and new.id not in {j.id for j in found}
    assert repo.queue_timed_out_for_project(pid, T0 + timedelta(seconds=100), timeout).id == old.id
    assert repo.queue_timed_out_for_project(pid, T0 + timedelta(seconds=110), timeout).id == new.id  # 가장 늦은 것
    assert repo.queue_timed_out_for_project(uuid4(), T0 + timedelta(seconds=110), timeout) is None

    # running 작업은 대기 기한 대상이 아니다. claim 시각은 가장 늦은 것이 나온다(다른 테스트 행보다 늦게)
    late = datetime(2099, 1, 1, tzinfo=UTC)
    old.claim("w", late, 60)
    repo.save(old)
    assert old.id not in {j.id for j in repo.queue_timed_out(late, timeout)}
    assert repo.last_claimed_at() == late


def test_has_live_lease(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    now = datetime(2999, 1, 1, tzinfo=UTC)  # 다른 테스트 행보다 늦게
    job = _job(created=now)
    repo.add(job)
    assert not repo.has_live_lease(now)  # queued는 리스가 없다
    job.claim("w", now, 60)
    repo.save(job)
    assert repo.has_live_lease(now + timedelta(seconds=59))
    assert not repo.has_live_lease(now + timedelta(seconds=60))


def test_next_claimable_orders_by_created_at_and_filters_kind(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    late = _job(JobKind.PREPROCESS, created=T0 + timedelta(seconds=2))
    early = _job(JobKind.RENDER, created=T0 + timedelta(seconds=1))
    repo.add(late)
    repo.add(early)
    now = T0 + timedelta(minutes=1)

    assert repo.next_claimable(now, None).id == early.id
    assert repo.next_claimable(now, [JobKind.PREPROCESS]).id == late.id
    assert repo.next_claimable(now, [JobKind.PLAN]) is None


def test_next_claimable_reclaims_expired_lease_but_not_exhausted(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    retry = _job(max_attempts=2, created=T0)
    exhausted = _job(max_attempts=1, created=T0 - timedelta(seconds=1))
    live = _job(max_attempts=3, created=T0 - timedelta(seconds=2))
    done = _job(created=T0 - timedelta(seconds=3))
    for job in (retry, exhausted, live, done):
        repo.add(job)
        job.claim("w", T0, 60)
        repo.save(job)
    live.heartbeat("w", T0 + timedelta(seconds=30), 600)
    done.succeed("w", T0)
    repo.save(live)
    repo.save(done)

    assert repo.next_claimable(T0 + timedelta(seconds=30), None) is None  # 리스가 아직 남았다
    after = T0 + timedelta(seconds=120)
    assert repo.next_claimable(after, None).id == retry.id
    assert [j.id for j in repo.expired_exhausted(after)] == [exhausted.id]
    assert repo.expired_exhausted(T0 + timedelta(seconds=30)) == []


# SKIP LOCKED: 별도 연결 두 개로 동시에 큐를 조회한다


@pytest.fixture
def repo_committed_jobs(migrated_database):
    """다른 연결에서도 보이도록 commit한 작업 두 개. 끝나면 지운다."""
    from core.matrix.grid_oracle_database_manager import get_engine

    engine = get_engine()
    jobs = [_job(created=T0), _job(created=T0 + timedelta(seconds=1))]
    with Session(engine) as session:
        for job in jobs:
            SqlAlchemyJobRepository(session).add(job)
        session.commit()
    yield engine, jobs
    with Session(engine) as session:
        session.execute(delete(JobOrm).where(JobOrm.id.in_([j.id for j in jobs])))
        session.commit()


def test_concurrent_sessions_skip_locked_job(repo_committed_jobs):
    engine, (first, second) = repo_committed_jobs
    now = T0 + timedelta(minutes=1)
    with engine.connect() as conn_a, engine.connect() as conn_b:
        tx_a, tx_b = conn_a.begin(), conn_b.begin()
        try:
            got_a = SqlAlchemyJobRepository(Session(conn_a)).next_claimable(now, None)
            got_b = SqlAlchemyJobRepository(Session(conn_b)).next_claimable(now, None)
            got_b2 = SqlAlchemyJobRepository(Session(conn_b)).get(second.id, for_update=True)
            assert got_a.id == first.id
            assert got_b.id == second.id
            assert got_b2.id == second.id
            # 두 작업 모두 잠겼으니 세 번째 조회는 빈손이다
            with engine.connect() as conn_c, conn_c.begin():
                assert SqlAlchemyJobRepository(Session(conn_c)).next_claimable(now, None) is None
        finally:
            tx_a.rollback()
            tx_b.rollback()



def test_expired_exhausted_for_project_skips_job_locked_by_other_session(migrated_database):
    """GET 정리가 complete 중인 작업을 덮어쓰지 않도록, 다른 세션이 잠근 작업은 건너뛴다."""
    from core.matrix.grid_oracle_database_manager import get_engine

    engine = get_engine()
    job = _job(max_attempts=1)
    job.claim("w1", T0, 60)
    expired = T0 + timedelta(seconds=60)
    with Session(engine) as session:
        SqlAlchemyJobRepository(session).add(job)
        session.commit()
    try:
        with engine.connect() as conn_a, engine.connect() as conn_b:
            tx_a, tx_b = conn_a.begin(), conn_b.begin()
            try:
                assert SqlAlchemyJobRepository(Session(conn_a)).get(job.id, for_update=True).id == job.id
                assert SqlAlchemyJobRepository(Session(conn_b)).expired_exhausted_for_project(
                    job.project_id, expired) is None
            finally:
                tx_a.rollback()
                tx_b.rollback()
        with engine.connect() as conn_c, conn_c.begin():
            assert SqlAlchemyJobRepository(Session(conn_c)).expired_exhausted_for_project(
                job.project_id, expired).id == job.id
    finally:
        with Session(engine) as session:
            session.execute(delete(JobOrm).where(JobOrm.id == job.id))
            session.commit()


# 프로젝트 조회(폴링)는 정리할 작업 행만 잠근다(G-6)


@pytest.fixture
def committed_running_job(migrated_database):
    """다른 연결에서도 보이도록 commit한 preprocessing 프로젝트와 running 작업(max_attempts=1). 끝나면 지운다."""
    from core.matrix.grid_oracle_database_manager import get_engine

    engine = get_engine()
    project = _project()
    project.mark_uploaded(10, T0)
    project.start_preprocessing(T0)
    job = _job(max_attempts=1, project_id=project.id)
    job.claim("w1", T0, SETTINGS.job_lease_seconds)
    with Session(engine) as session:
        SqlAlchemyProjectRepository(session).add(project)
        SqlAlchemyJobRepository(session).add(job)
        session.commit()
    yield engine, project, job
    with Session(engine) as session:
        session.execute(delete(JobOrm).where(JobOrm.id == job.id))
        session.execute(delete(ProjectOrm).where(ProjectOrm.id == project.id))
        session.commit()


def _get_project_in(conn, project, now):
    session = Session(conn)
    service = GetProjectService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                FakeObjectStorage(), FixedClock(now), SETTINGS)
    return service.execute(project.id, project.owner_id)


def _job_row_lockable(conn, job_id) -> bool:
    """다른 연결에서 작업 행을 NOWAIT로 잠글 수 있는지."""
    try:
        with conn.begin_nested():
            conn.execute(select(JobOrm.id).where(JobOrm.id == job_id).with_for_update(nowait=True))
        return True
    except OperationalError as exc:
        assert isinstance(exc.orig, LockNotAvailable)
        return False


def test_get_project_does_not_lock_live_running_job(committed_running_job):
    """리스가 남은 작업은 조회 트랜잭션이 열려 있어도 heartbeat·complete가 기다리지 않는다."""
    engine, project, job = committed_running_job
    with engine.connect() as conn_a, engine.connect() as conn_b:
        tx_a, tx_b = conn_a.begin(), conn_b.begin()
        try:
            assert _get_project_in(conn_a, project, T0 + timedelta(seconds=1)).status == "preprocessing"
            assert _job_row_lockable(conn_b, job.id)
        finally:
            tx_a.rollback()
            tx_b.rollback()


def test_get_project_locks_and_reaps_expired_exhausted_job(committed_running_job):
    """정리 대상은 그대로 잠그고 실패로 정리한다."""
    engine, project, job = committed_running_job
    with engine.connect() as conn_a, engine.connect() as conn_b:
        tx_a, tx_b = conn_a.begin(), conn_b.begin()
        try:
            dto = _get_project_in(conn_a, project, T0 + timedelta(seconds=SETTINGS.job_lease_seconds))
            assert dto.status == "failed" and dto.failure_code == "lease_expired"
            assert not _job_row_lockable(conn_b, job.id)
        finally:
            tx_a.rollback()
            tx_b.rollback()

# 객체 저장소·시계(네트워크 없음)


def _storage():
    client = create_r2_client("https://acc.r2.cloudflarestorage.com", "key-id", "secret")
    return client, R2ObjectStorage(client, "bucket")


def test_presigned_urls_contain_bucket_key_and_signature():
    _, storage = _storage()
    put = urlparse(storage.presign_put("projects/1/source", content_type="video/mp4", content_length=100,
                                       expires_seconds=60))
    get = urlparse(storage.presign_get("projects/1/artifacts/a.mp4", expires_seconds=120))

    assert put.path == "/bucket/projects/1/source"
    put_query = parse_qs(put.query)
    assert put_query["X-Amz-Expires"] == ["60"]
    assert set(put_query["X-Amz-SignedHeaders"][0].split(";")) >= {"content-type", "content-length"}
    assert put_query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "/auto/s3/" in put_query["X-Amz-Credential"][0]
    assert get.path == "/bucket/projects/1/artifacts/a.mp4"
    assert parse_qs(get.query)["X-Amz-Expires"] == ["120"]
    assert "X-Amz-Signature" in parse_qs(get.query)


def test_presigned_get_with_download_filename_forces_attachment():
    _, storage = _storage()
    get = urlparse(storage.presign_get("projects/1/artifacts/a.mp4", expires_seconds=60,
                                       download_filename="short-1.mp4"))
    assert parse_qs(get.query)["response-content-disposition"] == ['attachment; filename="short-1.mp4"']
    plain = urlparse(storage.presign_get("projects/1/artifacts/a.mp4", expires_seconds=60))
    assert "response-content-disposition" not in parse_qs(plain.query)


def test_presigned_put_without_type_and_length():
    _, storage = _storage()
    put = urlparse(storage.presign_put("projects/1/artifacts/a", content_type=None, content_length=None,
                                       expires_seconds=60))
    assert parse_qs(put.query)["X-Amz-SignedHeaders"] == ["host"]


def test_r2_client_has_short_timeouts_and_two_retries():
    """DB 행 잠금 안에서 head를 부르므로 기본값(60초+60초)보다 짧게 끊는다."""
    client, _ = _storage()
    config = client.meta.config
    assert (config.connect_timeout, config.read_timeout) == (5, 15)
    assert config.retries == {"mode": "standard", "total_max_attempts": 3}  # botocore가 첫 시도 + 재시도 2번으로 바꿔 둔다
    assert config.signature_version == "s3v4"


def test_head_returns_size_none_on_404_and_reraises_others():
    client, storage = _storage()
    params = {"Bucket": "bucket", "Key": "k"}
    with Stubber(client) as stub:
        stub.add_response("head_object", {"ContentLength": 42}, params)
        stub.add_client_error("head_object", "404", http_status_code=404, expected_params=params)
        stub.add_client_error("head_object", "NoSuchKey", http_status_code=404, expected_params=params)
        stub.add_client_error("head_object", "403", http_status_code=403, expected_params=params)
        assert storage.head("k") == 42
        assert storage.head("k") is None
        assert storage.head("k") is None
        with pytest.raises(StorageUnavailable, match="403"):
            storage.head("k")


def test_head_connection_failure_is_storage_unavailable():
    class Unreachable:
        def head_object(self, **kwargs):
            raise EndpointConnectionError(endpoint_url="https://acc.r2.cloudflarestorage.com")

    with pytest.raises(StorageUnavailable):
        R2ObjectStorage(Unreachable(), "bucket").head("k")


@pytest.mark.parametrize("error", [
    EndpointConnectionError(endpoint_url="https://acc.r2.cloudflarestorage.com"),
    ClientError({"Error": {"Code": "InvalidAccessKeyId"}}, "GetObject"),
])
def test_presign_failure_is_storage_unavailable(error):
    """presign에서 나는 boto 오류도 저장소 장애(503, heartbeat는 source_url null)로 바꾼다."""
    class Broken:
        def generate_presigned_url(self, *args, **kwargs):
            raise error

    storage = R2ObjectStorage(Broken(), "bucket")
    with pytest.raises(StorageUnavailable):
        storage.presign_get("k", expires_seconds=60)
    with pytest.raises(StorageUnavailable):
        storage.presign_put("k", content_type=None, content_length=None, expires_seconds=60)


def test_system_clock_is_utc_aware():
    assert SystemClock().now().utcoffset() == timedelta(0)


# 사용자 단위 잠금: 같은 사용자의 업로드 완료 두 건이 동시에 와도 진행 중 한도를 넘지 않는다


def test_owner_lock_serializes_active_limit_across_sessions(migrated_database):
    from core.matrix.grid_oracle_database_manager import get_engine

    engine = get_engine()
    owner = uuid4()
    settings = SETTINGS.model_copy(update={"max_active_projects_per_user": 1})
    storage, clock = FakeObjectStorage(), FixedClock(T0)
    made = [Project.create(project_id=uuid4(), owner_id=owner, filename="a.mp4", content_type="video/mp4",
                           size_bytes=10, max_size_bytes=100, now=T0) for _ in range(2)]
    with Session(engine) as session:
        for p in made:
            SqlAlchemyProjectRepository(session).add(p)
            storage.sizes[p.source_key] = 10
        session.commit()

    first_done, release = threading.Event(), threading.Event()
    results: dict[str, str] = {}

    def complete(name: str, project: Project, hold: bool) -> None:
        with Session(engine) as session:
            try:
                CompleteUploadService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                      storage, clock, settings).execute(project.id, owner)
                if hold:  # 잠금을 쥔 채 commit을 미룬다
                    first_done.set()
                    release.wait(5)
                session.commit()
                results[name] = "ok"
            except TooManyActiveProjects:
                session.rollback()
                results[name] = "limit"

    first = threading.Thread(target=complete, args=("first", made[0], True))
    second = threading.Thread(target=complete, args=("second", made[1], False))
    try:
        first.start()
        assert first_done.wait(5)
        second.start()
        second.join(0.5)
        assert second.is_alive()  # 첫 요청이 commit할 때까지 기다린다
        release.set()
        first.join(5)
        second.join(5)
        assert results == {"first": "ok", "second": "limit"}
    finally:
        release.set()
        first.join(5)
        second.join(5)
        with Session(engine) as session:
            ids = [p.id for p in made]
            session.execute(delete(JobOrm).where(JobOrm.project_id.in_(ids)))
            session.execute(delete(ProjectOrm).where(ProjectOrm.id.in_(ids)))
            session.commit()
