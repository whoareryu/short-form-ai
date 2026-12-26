"""로그인 유스케이스 구현."""

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID, uuid4

from apps.identity.app.dtos.auth_dtos import ProviderProfile, SessionDto, TokenLoginDto, UserDto
from apps.identity.app.ports.input.auth_use_cases import (
    CompleteLogin,
    GetMe,
    Logout,
    SetNickname,
    StartLogin,
    TokenLogin,
)
from apps.identity.app.ports.output.app_token_verifier import TokenVerifiers
from apps.identity.app.ports.output.clock import Clock
from apps.identity.app.ports.output.oauth_provider import Providers
from apps.identity.app.ports.output.session_store import SessionStore
from apps.identity.app.ports.output.user_repository import UserRepository
from apps.identity.domain.entities.user import User
from apps.identity.domain.errors import (
    AccessRestricted,
    NicknameTaken,
    ProviderNotConfigured,
    UnknownProvider,
    UserAlreadyExists,
    UserNotFound,
)
from apps.identity.domain.value_objects.nickname import Nickname
from apps.identity.domain.value_objects.provider import Provider


def _provider[T](providers: Mapping[Provider, T], name: str) -> tuple[Provider, T]:
    try:
        provider = Provider(name)
    except ValueError:
        raise UnknownProvider(f"지원하지 않는 로그인 제공자: {name}") from None
    if provider not in providers:
        raise ProviderNotConfigured(f"{provider} 로그인이 설정되지 않았다")
    return provider, providers[provider]


def _login(kind: Provider, profile: ProviderProfile, users: UserRepository, sessions: SessionStore,
           now: datetime, allowed: frozenset[str]) -> tuple[User, SessionDto]:
    """제공자 계정으로 사용자를 찾거나 만들고 세션을 발급한다. 웹 콜백과 앱 토큰 로그인이 같이 쓴다.
    허용 목록(소문자 이메일)이 있으면 사용자를 찾거나 만들기 전에 검사한다."""
    if allowed and (profile.email or "").strip().lower() not in allowed:
        raise AccessRestricted("지금은 개발 중이라 초대된 사용자만 이용할 수 있어요", email=profile.email)
    user = users.get_by_subject(kind, profile.subject)
    if user is None:
        user = User.create(user_id=uuid4(), provider=kind, provider_subject=profile.subject,
                           email=profile.email, name=profile.name, now=now)
        try:
            users.add(user)
        except UserAlreadyExists:  # 같은 계정의 첫 로그인이 동시에 들어와 다른 요청이 먼저 만들었다
            user = users.get_by_subject(kind, profile.subject)
            if user is None:
                raise
        else:
            return user, sessions.create(user.id, now)
    user.record_login(email=profile.email, name=profile.name, now=now)
    users.save(user)
    return user, sessions.create(user.id, now)


def _to_dto(user: User) -> UserDto:
    return UserDto(id=user.id, provider=user.provider.value, name=user.name,
                   nickname=user.nickname.value if user.nickname else None, email=user.email)


class StartLoginService(StartLogin):
    def __init__(self, providers: Providers) -> None:
        self._providers = providers

    def execute(self, provider: str, state: str, code_verifier: str) -> str:
        return _provider(self._providers, provider)[1].authorize_url(state, code_verifier)


class CompleteLoginService(CompleteLogin):
    def __init__(self, providers: Providers, users: UserRepository, sessions: SessionStore, clock: Clock,
                 allowed_emails: frozenset[str]) -> None:
        self._providers = providers
        self._users = users
        self._sessions = sessions
        self._clock = clock
        self._allowed = allowed_emails

    def execute(self, provider: str, code: str, code_verifier: str) -> str:
        kind, oauth = _provider(self._providers, provider)
        profile = oauth.fetch_profile(code, code_verifier)
        return _login(kind, profile, self._users, self._sessions, self._clock.now(), self._allowed)[1].token


class TokenLoginService(TokenLogin):
    def __init__(self, verifiers: TokenVerifiers, users: UserRepository, sessions: SessionStore,
                 clock: Clock, allowed_emails: frozenset[str]) -> None:
        self._verifiers = verifiers
        self._users = users
        self._sessions = sessions
        self._clock = clock
        self._allowed = allowed_emails

    def execute(self, provider: str, token: str) -> TokenLoginDto:
        kind, verifier = _provider(self._verifiers, provider)
        profile = verifier.verify(token)
        user, session = _login(kind, profile, self._users, self._sessions, self._clock.now(), self._allowed)
        return TokenLoginDto(session_token=session.token, expires_at=session.expires_at, user=_to_dto(user))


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
