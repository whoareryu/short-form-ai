"""Job ↔ ORM 변환."""

from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.domain.entities.job import Job
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus


def to_orm(job: Job) -> JobOrm:
    return JobOrm(
        id=job.id,
        project_id=job.project_id,
        kind=job.kind.value,
        status=job.status.value,
        payload=job.payload,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        worker_id=job.worker_id,
        lease_expires_at=job.lease_expires_at,
        last_error=job.last_error,
        available_at=job.available_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
        claimed_at=job.claimed_at,
        llm_cost_usd=job.llm_cost_usd,
    )


def to_entity(row: JobOrm) -> Job:
    return Job(
        id=row.id,
        project_id=row.project_id,
        kind=JobKind(row.kind),
        status=JobStatus(row.status),
        payload=row.payload,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        worker_id=row.worker_id,
        lease_expires_at=row.lease_expires_at,
        last_error=row.last_error,
        available_at=row.available_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        claimed_at=row.claimed_at,
        llm_cost_usd=row.llm_cost_usd,
    )
