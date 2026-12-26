"""사용자 저장소 포트."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from apps.identity.domain.entities.user import User
from apps.identity.domain.value_objects.provider import Provider


class UserRepository(ABC):
    @abstractmethod
    def get(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    def get_by_subject(self, provider: Provider, subject: str) -> User | None: ...

    @abstractmethod
    def add(self, user: User) -> None:
        """같은 (provider, subject) 사용자가 이미 있으면 UserAlreadyExists."""

    @abstractmethod
    def save(self, user: User) -> None:
        """닉네임이 다른 사용자와 겹치면 NicknameTaken."""

    @abstractmethod
    def nickname_taken(self, key: str, except_user_id: UUID) -> bool: ...

    @abstractmethod
    def delete(self, user_id: UUID) -> None: ...

    @abstractmethod
    def ids_last_login_before(self, cutoff: datetime) -> list[UUID]:
        """마지막 로그인이 cutoff보다 이른 사용자. 세션은 session_days(30일)면 끝나 다시 로그인해야 하므로 미접속 기준이 된다."""
