"""고객 정보 유스케이스 인터페이스."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.admin.app.dtos.customer_dtos import CustomerDetail, CustomerPage, RevealedEmail, RevealEmail


class ListCustomers(ABC):
    @abstractmethod
    def execute(self, cursor: str | None) -> CustomerPage:
        """커서를 읽을 수 없으면 InvalidCursor."""


class GetCustomer(ABC):
    @abstractmethod
    def execute(self, user_id: UUID) -> CustomerDetail:
        """없으면 CustomerNotFound."""


class RevealCustomerEmail(ABC):
    @abstractmethod
    def execute(self, command: RevealEmail) -> RevealedEmail:
        """이메일 원문. 감사 기록은 미들웨어가 남긴다. 없으면 CustomerNotFound."""
