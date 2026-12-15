"""관리자 감사 로그 포트. 더하기만 한다."""

from abc import ABC, abstractmethod

from apps.admin.domain.entities.audit_entry import AuditEntry


class AuditLog(ABC):
    @abstractmethod
    def add(self, entry: AuditEntry) -> None: ...
