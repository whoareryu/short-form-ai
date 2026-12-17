"""숏폼 다운로드 기록 포트."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class ShortDownloadLog(ABC):
    @abstractmethod
    def record(self, project_id: UUID, short_id: str, now: datetime) -> None:
        """다운로드 한 번을 센다(횟수, 처음·마지막 시각). 동시에 불러도 빠지지 않는다."""
