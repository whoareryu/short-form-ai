"""저장소와 작업 큐 테스트."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from botocore.stub import Stubber
from sqlalchemy import delete
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.clock.system_clock import SystemClock
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.adapter.outbound.repositories.sqlalchemy_job_repository import SqlAlchemyJobRepository
from apps.editing.adapter.outbound.repositories.sqlalchemy_project_repository import (
    SqlAlchemyProjectRepository,
)
from apps.editing.adapter.outbound.storage.r2_object_storage import R2ObjectStorage, create_r2_client
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus, MediaKind, ProjectStatus, SubtitleStyle
from apps.editing.domain.value_objects.transcript import TranscriptSegment

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _project() -> Project:
    return Project.create(
        project_id=uuid4(), filename="a.mp4", content_type="video/mp4", size_bytes=10, max_size_bytes=100, now=T0
    )


def _job(kind=JobKind.PREPROCESS, *, created=T0, max_attempts=3, payload=None) -> Job:
    return Job.enqueue(
        job_id=uuid4(), project_id=uuid4(), kind=kind, payload=payload or {}, max_attempts=max_attempts, now=created
    )


def _fields(entity, names):
    return {n: getattr(entity, n) for n in names}


PROJECT_FIELDS = (
    "id filename content_type size_bytes status media_kind persons protagonist_person_id blur_enabled "
    "transcript shorts failure_reason created_at updated_at"
).split()
JOB_FIELDS = (
    "id project_id kind status payload attempts max_attempts worker_id lease_expires_at last_error "
    "created_at updated_at"
).split()


# Project


def test_project_round_trip_through_every_state(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)

    project.mark_uploaded(10, T0)
    project.start_preprocessing(T0)
    project.record_preprocessing(MediaKind.SPEECH, [Person("p1", "persons/p1.jpg"), Person("p2", "p2.jpg")], T0)
    project.select_protagonist("p1", True, T0)
    project.record_analysis([TranscriptSegment("s1", 0, 1.5, "안녕"), TranscriptSegment("s2", 1.5, 3.0, "hi")], T0)
    project.confirm_transcript({"s1": "반가워"}, T0)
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


def test_project_save_after_get_for_update_and_failure(db_session):
    repo = SqlAlchemyProjectRepository(db_session)
    project = _project()
    repo.add(project)

    locked = repo.get(project.id, for_update=True)
    locked.fail("boom", T0 + timedelta(minutes=1))
    repo.save(locked)
    db_session.expunge_all()

    loaded = repo.get(project.id)
    assert (loaded.status, loaded.failure_reason) == (ProjectStatus.FAILED, "boom")
    assert loaded.updated_at == T0 + timedelta(minutes=1)


def test_project_get_missing_returns_none(db_session):
    assert SqlAlchemyProjectRepository(db_session).get(uuid4()) is None
    assert SqlAlchemyProjectRepository(db_session).get(uuid4(), for_update=True) is None


# Job


def test_job_round_trip_and_save(db_session):
    repo = SqlAlchemyJobRepository(db_session)
    job = _job(JobKind.ANALYZE, payload={"media_kind": "speech", "blur_enabled": True, "x": 1.5})
    repo.add(job)
    db_session.expunge_all()
    assert _fields(repo.get(job.id), JOB_FIELDS) == _fields(job, JOB_FIELDS)

    locked = repo.get(job.id, for_update=True)
    locked.claim("w1", T0, 60)
    locked.fail("w1", "oops", True, T0 + timedelta(seconds=1))
    repo.save(locked)
    db_session.expunge_all()

    loaded = repo.get(job.id)
    assert _fields(loaded, JOB_FIELDS) == _fields(locked, JOB_FIELDS)
    assert (loaded.status, loaded.attempts, loaded.last_error) == (JobStatus.QUEUED, 1, "oops")
    assert repo.get(uuid4()) is None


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


def test_presigned_put_without_type_and_length():
    _, storage = _storage()
    put = urlparse(storage.presign_put("projects/1/artifacts/a", content_type=None, content_length=None,
                                       expires_seconds=60))
    assert parse_qs(put.query)["X-Amz-SignedHeaders"] == ["host"]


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
        with pytest.raises(Exception, match="403"):
            storage.head("k")


def test_system_clock_is_utc_aware():
    assert SystemClock().now().utcoffset() == timedelta(0)
