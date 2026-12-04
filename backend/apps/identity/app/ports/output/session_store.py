"""로그인 세션 포트."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class SessionStore(ABC):
    @abstractmethod
    def create(self, user_id: UUID, now: datetime) -> str:
        """세션을 만들고 쿠키에 넣을 토큰을 돌려준다."""

    @abstractmethod
    def revoke(self, token: str) -> None: ...
