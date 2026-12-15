"""다른 BC(identity·editing)와 세션 테이블에서 고객 정보를 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from apps.admin.app.dtos.customer_dtos import CustomerProject, CustomerRecord
from apps.admin.domain.value_objects.customer_cursor import CustomerCursor


class CustomerReader(ABC):
    @abstractmethod
    def page(self, after: CustomerCursor | None, limit: int, now: datetime) -> list[CustomerRecord]:
        """(최근 활동, id) 내림차순으로 after 다음부터 limit명."""

    @abstractmethod
    def get(self, user_id: UUID, now: datetime) -> CustomerRecord | None: ...

    @abstractmethod
    def projects(self, user_id: UUID) -> list[CustomerProject]:
        """최근에 만든 것부터."""
