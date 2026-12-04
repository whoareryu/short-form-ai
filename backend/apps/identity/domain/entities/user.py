"""User Aggregate 루트. 제공자 계정 하나가 사용자 하나다(이메일이 같아도 합치지 않는다)."""

from datetime import datetime
from uuid import UUID

from apps.identity.domain.errors import OAuthFailed
from apps.identity.domain.value_objects.nickname import Nickname
from apps.identity.domain.value_objects.provider import Provider

MAX_SUBJECT_LENGTH = 255


class User:
    """생성자는 `create()`와 ORM 매퍼(복원)만 쓴다."""

    def __init__(self, *, id: UUID, provider: Provider, provider_subject: str, email: str | None,
                 name: str | None, nickname: Nickname | None, created_at: datetime,
                 last_login_at: datetime) -> None:
        self._id = id
        self._provider = provider
        self._provider_subject = provider_subject
        self._email = email
        self._name = name
        self._nickname = nickname
        self._created_at = created_at
        self._last_login_at = last_login_at

    @classmethod
    def create(cls, *, user_id: UUID, provider: Provider, provider_subject: str, email: str | None,
               name: str | None, now: datetime) -> "User":
        if not 1 <= len(provider_subject) <= MAX_SUBJECT_LENGTH:
            raise OAuthFailed("제공자 사용자 ID가 올바르지 않다")
        return cls(id=user_id, provider=provider, provider_subject=provider_subject, email=email,
                   name=name, nickname=None, created_at=now, last_login_at=now)

    def record_login(self, *, email: str | None, name: str | None, now: datetime) -> None:
        """로그인할 때마다 제공자가 준 최신 이메일·이름으로 맞춘다."""
        self._email = email
        self._name = name
        self._last_login_at = now

    def change_nickname(self, nickname: Nickname) -> None:
        """중복 검사는 저장소가 맡는다(다른 사용자를 알아야 해서)."""
        self._nickname = nickname

    @property
    def id(self) -> UUID:
        return self._id

    @property
    def provider(self) -> Provider:
        return self._provider

    @property
    def provider_subject(self) -> str:
        return self._provider_subject

    @property
    def email(self) -> str | None:
        return self._email

    @property
    def name(self) -> str | None:
        return self._name

    @property
    def nickname(self) -> Nickname | None:
        return self._nickname

    @property
    def created_at(self) -> datetime:
        return self._created_at

    @property
    def last_login_at(self) -> datetime:
        return self._last_login_at
