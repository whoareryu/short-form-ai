"""admin 유스케이스 인터페이스."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.admin.app.dtos.admin_dtos import AdminCall, AdminMe


class RecordAdminCall(ABC):
    @abstractmethod
    def execute(self, call: AdminCall) -> None:
        """감사 로그에 한 줄 남긴다."""


class GetAdminMe(ABC):
    @abstractmethod
    def execute(self, user_id: UUID) -> AdminMe: ...
