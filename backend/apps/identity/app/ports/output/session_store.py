"""로그인 세션 포트."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from apps.identity.app.dtos.auth_dtos import SessionDto


class SessionStore(ABC):
    @abstractmethod
    def create(self, user_id: UUID, now: datetime) -> SessionDto:
        """세션을 만들고 클라이언트에 줄 토큰과 만료 시각을 돌려준다."""

    @abstractmethod
    def revoke(self, token: str) -> None: ...
