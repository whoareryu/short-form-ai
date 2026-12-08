"""작업자 내부 API 라우터."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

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
from apps.editing.adapter.inbound.api.v1.worker_auth import require_worker_token
from apps.editing.adapter.inbound.mappers import job_mappers as m
from apps.editing.app.ports.input.worker_use_cases import (
    ClaimJob,
    CompleteJob,
    FailJob,
    HeartbeatJob,
    IssueArtifactUrls,
)
from apps.editing.dependencies.editing_dependencies import (
    get_claim_job,
    get_complete_job,
    get_fail_job,
    get_heartbeat_job,
    get_issue_artifact_urls,
)

router = APIRouter(
    prefix="/api/v1/internal/jobs",
    tags=["internal-jobs"],
    dependencies=[Depends(require_worker_token)],
    include_in_schema=False,  # 작업자 전용 API는 공개 문서에 싣지 않는다
)


@router.post(
    "/claim",
    response_model=ClaimedJobResponse,
    responses={status.HTTP_204_NO_CONTENT: {"description": "받을 작업 없음"}},
)
def claim_job(req: ClaimJobRequest, use_case: Annotated[ClaimJob, Depends(get_claim_job)]):
    dto = use_case.execute(m.to_claim_command(req))
    if dto is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    return m.to_claimed_response(dto)


@router.post("/{job_id}/heartbeat")
def heartbeat_job(
    job_id: UUID, req: WorkerRequest, use_case: Annotated[HeartbeatJob, Depends(get_heartbeat_job)]
) -> JobLeaseResponse:
    return m.to_lease_response(use_case.execute(m.to_worker_command(job_id, req)))


@router.post("/{job_id}/complete", status_code=status.HTTP_204_NO_CONTENT)
def complete_job(
    job_id: UUID, req: CompleteJobRequest, use_case: Annotated[CompleteJob, Depends(get_complete_job)]
) -> None:
    use_case.execute(m.to_complete_command(job_id, req))


@router.post("/{job_id}/fail", status_code=status.HTTP_204_NO_CONTENT)
def fail_job(job_id: UUID, req: FailJobRequest, use_case: Annotated[FailJob, Depends(get_fail_job)]) -> None:
    use_case.execute(m.to_fail_command(job_id, req))


@router.post("/{job_id}/artifact-urls")
def issue_artifact_urls(
    job_id: UUID,
    req: ArtifactUrlsRequest,
    use_case: Annotated[IssueArtifactUrls, Depends(get_issue_artifact_urls)],
) -> ArtifactUrlsResponse:
    return m.to_artifact_urls_response(use_case.execute(m.to_artifact_urls_command(job_id, req)))
