"""프로젝트 기록 삭제 유스케이스 입력 포트. 탈퇴(사용자 단위)와 보유기간 정리(만든 날 단위)가 쓴다."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class EraseOwnerProjects(ABC):
    @abstractmethod
    def busy(self, owner_id: UUID) -> bool:
        """처리 중 작업이 있는 프로젝트가 있는가."""

    @abstractmethod
    def count(self, owner_id: UUID) -> dict[str, int]:
        """지울 행 수(테이블 이름 → 수)와 R2 객체 수(r2_objects)."""

    @abstractmethod
    def erase(self, owner_id: UUID) -> dict[str, int]:
        """R2를 먼저 지우고 행을 지운다. 이름은 count와 같다."""


class PruneOldProjects(ABC):
    @abstractmethod
    def execute(self, cutoff: datetime) -> dict[str, int]:
        """cutoff 전에 만든 프로젝트를 지운다. 처리 중 작업이 있는 것은 건너뛴다(skipped)."""
