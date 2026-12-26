"""프로젝트와 딸린 행(작업·평가·다운로드)을 통째로 지우는 저장소 포트. 탈퇴와 보유기간 정리가 쓴다."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class ProjectDataStore(ABC):
    @abstractmethod
    def owned_project_ids(self, owner_id: UUID) -> list[UUID]: ...

    @abstractmethod
    def project_ids_created_before(self, cutoff: datetime) -> list[UUID]: ...

    @abstractmethod
    def busy_project_ids(self, project_ids: list[UUID]) -> set[UUID]:
        """작업자가 처리하고 있거나 처리할 차례인 작업(queued·running)이 있는 프로젝트."""

    @abstractmethod
    def count_rows(self, project_ids: list[UUID]) -> dict[str, int]:
        """테이블 이름 → 지울 행 수."""

    @abstractmethod
    def delete_rows(self, project_ids: list[UUID]) -> dict[str, int]:
        """딸린 행부터 지우고 테이블 이름 → 지운 행 수를 돌려준다."""
