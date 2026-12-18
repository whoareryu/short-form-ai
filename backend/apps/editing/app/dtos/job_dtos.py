"""작업자 유스케이스 입출력."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

MAX_ARTIFACT_URLS = 50


class ClaimJobCommand(BaseModel):
    worker_id: str = Field(min_length=1, max_length=100)
    kinds: list[str] | None = None


class ClaimedJobDto(BaseModel):
    job_id: UUID
    project_id: UUID
    kind: str
    attempt: int
    payload: dict[str, Any]
    source_url: str
    lease_expires_at: datetime


class JobWorkerCommand(BaseModel):
    job_id: UUID
    worker_id: str


class JobLeaseDto(BaseModel):
    job_id: UUID
    lease_expires_at: datetime
    source_url: str | None  # 리스를 연장할 때마다 새로 발급한다. 저장소 장애면 None


class CompleteJobCommand(BaseModel):
    job_id: UUID
    worker_id: str
    result: dict[str, Any]


class FailJobCommand(BaseModel):
    job_id: UUID
    worker_id: str
    error: str = Field(min_length=1, max_length=2000)
    retryable: bool
    reason: Literal["source_too_long", "clips_too_long"] | None = None  # 작업자가 알린 실패 사유. 있으면 재시도하지 않는다


class ArtifactUrlsCommand(BaseModel):
    job_id: UUID
    worker_id: str
    put: list[str]
    get: list[str]

    @model_validator(mode="after")
    def _limit_total(self) -> "ArtifactUrlsCommand":
        if len(self.put) + len(self.get) > MAX_ARTIFACT_URLS:
            raise ValueError(f"산출물 URL은 합계 {MAX_ARTIFACT_URLS}개 이하")
        return self


class ArtifactUrlsDto(BaseModel):
    put: dict[str, str]
    get: dict[str, str]


class WorkerStatusDto(BaseModel):
    last_claimed_at: datetime | None  # 받은 작업이 없으면 None
