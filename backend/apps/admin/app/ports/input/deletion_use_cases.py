"""회원 삭제 때 감사 로그가 할 일. 그 사용자가 남긴 행을 끊고, 삭제 결과를 한 줄 남긴다."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class AuditAccountDeletion(ABC):
    @abstractmethod
    def count(self, user_id: UUID) -> int:
        """끊을 행 수."""

    @abstractmethod
    def unlink(self, user_id: UUID) -> int: ...

    @abstractmethod
    def record(self, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        """action=user_delete, target=user:<id>, actor 없음. reason은 지운 수 요약."""
