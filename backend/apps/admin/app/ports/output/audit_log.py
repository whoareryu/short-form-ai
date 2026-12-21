"""관리자 감사 로그 포트. 더하기만 하고, 회원 삭제 때만 그 사용자를 끊는다."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.admin.domain.entities.audit_entry import AuditEntry


class AuditLog(ABC):
    @abstractmethod
    def add(self, entry: AuditEntry) -> None: ...

    @abstractmethod
    def count_actor(self, user_id: UUID) -> int: ...

    @abstractmethod
    def unlink_actor(self, user_id: UUID) -> int:
        """그 사용자가 남긴 행은 두고 actor_user_id만 NULL로 바꾼다. 바꾼 행 수."""
