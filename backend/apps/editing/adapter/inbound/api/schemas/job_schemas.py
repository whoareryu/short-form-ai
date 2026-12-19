"""작업자 API 요청·응답 형식."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from apps.editing.app.dtos.text import Text

MAX_ARTIFACT_URLS = 50
WorkerId = Annotated[Text, Field(min_length=1, max_length=100)]
JobKindName = Literal["preprocess", "analyze", "plan", "render", "compose", "promo_render", "diary_compose", "diary_render"]  # 도메인 JobKind와 같은 값
FailReasonName = Literal["source_too_long", "clips_too_long"]  # 작업자가 알리는 실패 사유. 도메인 FailureCode 값의 일부


class ClaimJobRequest(BaseModel):
    worker_id: WorkerId
    kinds: list[JobKindName] | None = Field(default=None, min_length=1)


class ClaimedJobResponse(BaseModel):
    job_id: UUID
    project_id: UUID
    kind: JobKindName
    attempt: int
    payload: dict[str, Any]
    source_url: str
    lease_expires_at: datetime


class WorkerRequest(BaseModel):
    worker_id: WorkerId


class JobLeaseResponse(BaseModel):
    job_id: UUID
    lease_expires_at: datetime
    source_url: str | None  # 저장소 장애로 발급하지 못하면 null


class CompleteJobRequest(BaseModel):
    worker_id: WorkerId
    result: dict[str, Any]


class FailJobRequest(BaseModel):
    worker_id: WorkerId
    error: Text = Field(min_length=1, max_length=2000)
    retryable: bool = False
    reason: FailReasonName | None = None  # 있으면 재시도하지 않고 프로젝트 실패 사유로 쓴다


class ArtifactUrlsRequest(BaseModel):
    worker_id: WorkerId
    put: list[str] = []
    get: list[str] = []

    @model_validator(mode="after")
    def _limit_total(self) -> "ArtifactUrlsRequest":
        if len(self.put) + len(self.get) > MAX_ARTIFACT_URLS:
            raise ValueError(f"산출물 URL은 합계 {MAX_ARTIFACT_URLS}개 이하")
        return self


class ArtifactUrlsResponse(BaseModel):
    put: dict[str, str]
    get: dict[str, str]
