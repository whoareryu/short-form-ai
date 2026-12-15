"""다른 BC(identity)의 사용자 정보를 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from uuid import UUID


class UserReader(ABC):
    @abstractmethod
    def nickname(self, user_id: UUID) -> str | None:
        """닉네임. 정하지 않았거나 사용자가 없으면 None."""
