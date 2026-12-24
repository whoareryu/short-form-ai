"""다른 BC(editing)의 작업 대기열과 작업자 흔적을 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.admin.app.dtos.resource_dtos import WorkerActivity


class JobQueueReader(ABC):
    @abstractmethod
    def status_counts(self) -> dict[str, int]:
        """상태별 작업 수. 없는 상태는 빠진다."""

    @abstractmethod
    def oldest_queued_created_at(self) -> datetime | None:
        """queued 작업 중 가장 먼저 만든 시각. 없으면 None."""

    @abstractmethod
    def worker_activity(self) -> WorkerActivity: ...
