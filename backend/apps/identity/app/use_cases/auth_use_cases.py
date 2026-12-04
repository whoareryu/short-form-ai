"""로그인 유스케이스 구현."""

from collections.abc import Mapping
from uuid import UUID, uuid4

from apps.identity.app.dtos.auth_dtos import UserDto
from apps.identity.app.ports.input.auth_use_cases import CompleteLogin, GetMe, Logout, SetNickname, StartLogin
from apps.identity.app.ports.output.clock import Clock
from apps.identity.app.ports.output.oauth_provider import OAuthProvider
from apps.identity.app.ports.output.session_store import SessionStore
from apps.identity.app.ports.output.user_repository import UserRepository
from apps.identity.domain.entities.user import User
from apps.identity.domain.errors import (
    NicknameTaken,
    ProviderNotConfigured,
    UnknownProvider,
    UserAlreadyExists,
    UserNotFound,
)
from apps.identity.domain.value_objects.nickname import Nickname
from apps.identity.domain.value_objects.provider import Provider

Providers = Mapping[Provider, OAuthProvider]


def _provider(providers: Providers, name: str) -> tuple[Provider, OAuthProvider]:
    try:
        provider = Provider(name)
    except ValueError:
        raise UnknownProvider(f"지원하지 않는 로그인 제공자: {name}") from None
    if provider not in providers:
        raise ProviderNotConfigured(f"{provider} 로그인이 설정되지 않았다")
    return provider, providers[provider]


def _to_dto(user: User) -> UserDto:
    return UserDto(id=user.id, provider=user.provider.value, name=user.name,
                   nickname=user.nickname.value if user.nickname else None, email=user.email)


class StartLoginService(StartLogin):
    def __init__(self, providers: Providers) -> None:
        self._providers = providers

    def execute(self, provider: str, state: str) -> str:
        return _provider(self._providers, provider)[1].authorize_url(state)


class CompleteLoginService(CompleteLogin):
    def __init__(self, providers: Providers, users: UserRepository, sessions: SessionStore, clock: Clock) -> None:
        self._providers = providers
        self._users = users
        self._sessions = sessions
        self._clock = clock

    def execute(self, provider: str, code: str) -> str:
        kind, oauth = _provider(self._providers, provider)
        profile = oauth.fetch_profile(code)
        now = self._clock.now()
        user = self._users.get_by_subject(kind, profile.subject)
        if user is None:
            user = User.create(user_id=uuid4(), provider=kind, provider_subject=profile.subject,
                               email=profile.email, name=profile.name, now=now)
            try:
                self._users.add(user)
            except UserAlreadyExists:  # 같은 계정의 첫 로그인이 동시에 들어와 다른 요청이 먼저 만들었다
                user = self._users.get_by_subject(kind, profile.subject)
                if user is None:
                    raise
            else:
                return self._sessions.create(user.id, now)
        user.record_login(email=profile.email, name=profile.name, now=now)
        self._users.save(user)
        return self._sessions.create(user.id, now)


class GetMeService(GetMe):
    def __init__(self, users: UserRepository) -> None:
        self._users = users

    def execute(self, user_id: UUID) -> UserDto:
        user = self._users.get(user_id)
        if user is None:
            raise UserNotFound("사용자 없음")
        return _to_dto(user)


class SetNicknameService(SetNickname):
    def __init__(self, users: UserRepository) -> None:
        self._users = users

    def execute(self, user_id: UUID, nickname: str) -> UserDto:
        value = Nickname(nickname.strip())
        user = self._users.get(user_id)
        if user is None:
            raise UserNotFound("사용자 없음")
        if self._users.nickname_taken(value.key, except_user_id=user.id):
            raise NicknameTaken("이미 쓰는 닉네임이다")
        user.change_nickname(value)
        self._users.save(user)  # 동시에 같은 닉네임을 정하면 저장소의 유일 제약이 NicknameTaken을 낸다
        return _to_dto(user)


class LogoutService(Logout):
    def __init__(self, sessions: SessionStore) -> None:
        self._sessions = sessions

    def execute(self, token: str) -> None:
        self._sessions.revoke(token)
