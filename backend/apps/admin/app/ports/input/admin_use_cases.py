"""admin 유스케이스 인터페이스."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.admin.app.dtos.admin_dtos import AdminCall, AdminMe, LlmCostReport


class RecordAdminCall(ABC):
    @abstractmethod
    def execute(self, call: AdminCall) -> None:
        """감사 로그에 한 줄 남긴다."""


class GetAdminMe(ABC):
    @abstractmethod
    def execute(self, user_id: UUID) -> AdminMe: ...


class GetLlmCosts(ABC):
    @abstractmethod
    def execute(self, period: str) -> LlmCostReport:
        """기간(today·7d·30d) 안 LLM 비용을 일별·작업 종류별로 더한다."""
