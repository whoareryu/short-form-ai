"""작업자 schema ↔ dto 변환."""

from uuid import UUID

from apps.editing.adapter.inbound.api.schemas.job_schemas import (
    ArtifactUrlsRequest,
    ArtifactUrlsResponse,
    ClaimedJobResponse,
    ClaimJobRequest,
    CompleteJobRequest,
    FailJobRequest,
    JobLeaseResponse,
    WorkerRequest,
)
from apps.editing.app.dtos.job_dtos import (
    ArtifactUrlsCommand,
    ArtifactUrlsDto,
    ClaimedJobDto,
    ClaimJobCommand,
    CompleteJobCommand,
    FailJobCommand,
    JobLeaseDto,
    JobWorkerCommand,
)


def to_claim_command(req: ClaimJobRequest) -> ClaimJobCommand:
    kinds = None if req.kinds is None else [str(k) for k in req.kinds]
    return ClaimJobCommand(worker_id=req.worker_id, kinds=kinds)


def to_worker_command(job_id: UUID, req: WorkerRequest) -> JobWorkerCommand:
    return JobWorkerCommand(job_id=job_id, worker_id=req.worker_id)


def to_complete_command(job_id: UUID, req: CompleteJobRequest) -> CompleteJobCommand:
    return CompleteJobCommand(job_id=job_id, worker_id=req.worker_id, result=req.result)


def to_fail_command(job_id: UUID, req: FailJobRequest) -> FailJobCommand:
    return FailJobCommand(job_id=job_id, worker_id=req.worker_id, error=req.error, retryable=req.retryable,
                          reason=req.reason)


def to_artifact_urls_command(job_id: UUID, req: ArtifactUrlsRequest) -> ArtifactUrlsCommand:
    return ArtifactUrlsCommand(job_id=job_id, worker_id=req.worker_id, put=req.put, get=req.get)


def to_claimed_response(dto: ClaimedJobDto) -> ClaimedJobResponse:
    return ClaimedJobResponse.model_validate(dto.model_dump())


def to_lease_response(dto: JobLeaseDto) -> JobLeaseResponse:
    return JobLeaseResponse.model_validate(dto.model_dump())


def to_artifact_urls_response(dto: ArtifactUrlsDto) -> ArtifactUrlsResponse:
    return ArtifactUrlsResponse.model_validate(dto.model_dump())
