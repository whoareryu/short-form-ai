"""Job 저장소 포트."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from apps.editing.domain.entities.job import Job
from apps.editing.domain.value_objects.statuses import JobKind


class JobRepository(ABC):
    @abstractmethod
    def add(self, job: Job) -> None: ...

    @abstractmethod
    def get(self, job_id: UUID, *, for_update: bool = False) -> Job | None: ...

    @abstractmethod
    def save(self, job: Job) -> None: ...

    @abstractmethod
    def next_claimable(self, now: datetime, kinds: Sequence[JobKind] | None) -> Job | None:
        """can_be_claimed인 작업 중 (available_at, created_at)이 가장 이른 것. 잠금 + SKIP LOCKED. kinds가 None이면 전부."""

    @abstractmethod
    def expired_exhausted(self, now: datetime) -> list[Job]:
        """is_expired_and_exhausted인 작업들. 잠금 + SKIP LOCKED."""

    @abstractmethod
    def latest_for_project(self, project_id: UUID, kind: JobKind) -> Job | None:
        """프로젝트의 해당 종류 작업 중 created_at이 가장 늦은 것."""

    @abstractmethod
    def expired_exhausted_for_project(self, project_id: UUID, now: datetime) -> Job | None:
        """프로젝트의 running 작업 중 created_at이 가장 늦은 것이 is_expired_and_exhausted이면 그것.
        그 행만 잠근다(SKIP LOCKED). 리스가 남은 작업은 잠그지 않는다."""
