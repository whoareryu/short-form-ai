"""Job 저장소 구현(작업 큐)."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.orm_mappers import job_orm_mapper as mapper
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.domain.entities.job import Job
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus


def _queue_timed_out(now: datetime, timeout_seconds: int):
    # Job.is_queue_timed_out과 같은 조건(available_at + 기한 <= now)
    return and_(JobOrm.status == JobStatus.QUEUED.value,
                JobOrm.available_at <= now - timedelta(seconds=timeout_seconds))


def _lease_expired(now: datetime):
    # Job._lease_expired와 같은 조건(만료 시각 <= now)
    return and_(JobOrm.status == JobStatus.RUNNING.value, JobOrm.lease_expires_at <= now)


class SqlAlchemyJobRepository(JobRepository):
    """commit하지 않는다. 큐 조회는 SKIP LOCKED로 다른 작업자가 잠근 행을 건너뛴다."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, job: Job) -> None:
        self._session.add(mapper.to_orm(job))
        self._session.flush()

    def get(self, job_id: UUID, *, for_update: bool = False) -> Job | None:
        stmt = select(JobOrm).where(JobOrm.id == job_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = self._session.scalars(stmt).one_or_none()
        return mapper.to_entity(row) if row else None

    def save(self, job: Job) -> None:
        self._session.merge(mapper.to_orm(job))
        self._session.flush()

    def next_claimable(self, now: datetime, kinds: Sequence[JobKind] | None) -> Job | None:
        # Job.can_be_claimed와 같은 조건
        stmt = select(JobOrm).where(
            or_(
                and_(JobOrm.status == JobStatus.QUEUED.value, JobOrm.available_at <= now),
                and_(_lease_expired(now), JobOrm.attempts < JobOrm.max_attempts),
            )
        )
        if kinds is not None:
            stmt = stmt.where(JobOrm.kind.in_([k.value for k in kinds]))
        stmt = (
            stmt.order_by(JobOrm.available_at, JobOrm.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        row = self._session.scalars(stmt).one_or_none()
        return mapper.to_entity(row) if row else None

    def expired_exhausted(self, now: datetime) -> list[Job]:
        stmt = (
            select(JobOrm)
            .where(_lease_expired(now), JobOrm.attempts >= JobOrm.max_attempts)
            .order_by(JobOrm.created_at)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        return [mapper.to_entity(row) for row in self._session.scalars(stmt)]

    def queue_timed_out(self, now: datetime, timeout_seconds: int) -> list[Job]:
        stmt = (
            select(JobOrm)
            .where(_queue_timed_out(now, timeout_seconds))
            .order_by(JobOrm.created_at)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        return [mapper.to_entity(row) for row in self._session.scalars(stmt)]

    def queue_timed_out_for_project(self, project_id: UUID, now: datetime, timeout_seconds: int) -> Job | None:
        stmt = (
            select(JobOrm)
            .where(JobOrm.project_id == project_id, _queue_timed_out(now, timeout_seconds))
            .order_by(JobOrm.created_at.desc())
            .limit(1)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        row = self._session.scalars(stmt).one_or_none()
        return mapper.to_entity(row) if row else None

    def last_claimed_at(self) -> datetime | None:
        return self._session.scalar(select(func.max(JobOrm.claimed_at)))

    def has_live_lease(self, now: datetime) -> bool:
        stmt = select(JobOrm.id).where(JobOrm.status == JobStatus.RUNNING.value, JobOrm.lease_expires_at > now).limit(1)
        return self._session.scalar(stmt) is not None

    def latest_for_project(self, project_id: UUID, kind: JobKind) -> Job | None:
        stmt = (
            select(JobOrm)
            .where(JobOrm.project_id == project_id, JobOrm.kind == kind.value)
            .order_by(JobOrm.created_at.desc())
            .limit(1)
        )
        row = self._session.scalars(stmt).one_or_none()
        return mapper.to_entity(row) if row else None

    def expired_exhausted_for_project(self, project_id: UUID, now: datetime) -> Job | None:
        # 최신 running 작업은 잠그지 않고 고른 뒤, 정리 조건에 맞을 때만 그 행을 잠근다.
        # 잠긴 행은 다시 검사한 최신 값으로 조건을 본다(heartbeat가 먼저 commit했으면 빠진다).
        latest_running = (
            select(JobOrm.id)
            .where(JobOrm.project_id == project_id, JobOrm.status == JobStatus.RUNNING.value)
            .order_by(JobOrm.created_at.desc())
            .limit(1)
            .scalar_subquery()
        )
        stmt = (
            select(JobOrm)
            .where(JobOrm.id == latest_running, _lease_expired(now), JobOrm.attempts >= JobOrm.max_attempts)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        row = self._session.scalars(stmt).one_or_none()
        return mapper.to_entity(row) if row else None
