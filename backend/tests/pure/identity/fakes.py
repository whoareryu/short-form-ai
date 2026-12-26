"""identity 시스템 경계 포트의 가짜 구현."""

from datetime import datetime, timedelta
from uuid import UUID

from apps.identity.app.dtos.auth_dtos import ProviderProfile, SessionDto
from apps.identity.app.ports.output.app_token_verifier import AppTokenVerifier
from apps.identity.app.ports.output.clock import Clock
from apps.identity.app.ports.output.oauth_provider import OAuthProvider
from apps.identity.app.ports.output.session_store import SessionStore
from apps.identity.app.ports.output.user_repository import UserRepository
from apps.identity.domain.entities.user import User
from apps.identity.domain.errors import InvalidProviderToken, NicknameTaken, OAuthFailed, UserAlreadyExists
from apps.identity.domain.value_objects.provider import Provider


class FakeOAuth(OAuthProvider):
    """code → 프로필 표. 표에 없는 code는 실패한다."""

    def __init__(self, name: str, profiles: dict[str, ProviderProfile] | None = None) -> None:
        self.name = name
        self.profiles = profiles or {}
        self.verifiers: list[str] = []  # authorize_url·fetch_profile이 받은 code_verifier(순서대로)

    def authorize_url(self, state: str, code_verifier: str) -> str:
        self.verifiers.append(code_verifier)
        return f"https://{self.name}.test/authorize?state={state}"

    def fetch_profile(self, code: str, code_verifier: str) -> ProviderProfile:
        self.verifiers.append(code_verifier)
        if code not in self.profiles:
            raise OAuthFailed("잘못된 code")
        return self.profiles[code]


class FakeAppTokenVerifier(AppTokenVerifier):
    """앱 토큰 → 프로필 표. 표에 없는 토큰은 무효다."""

    def __init__(self, profiles: dict[str, ProviderProfile] | None = None) -> None:
        self.profiles = profiles or {}

    def verify(self, token: str) -> ProviderProfile:
        if token not in self.profiles:
            raise InvalidProviderToken("무효 토큰")
        return self.profiles[token]


class InMemoryUserRepository(UserRepository):
    def __init__(self) -> None:
        self.items: dict[UUID, User] = {}

    def get(self, user_id: UUID) -> User | None:
        return self.items.get(user_id)

    def get_by_subject(self, provider: Provider, subject: str) -> User | None:
        return next((u for u in self.items.values()
                     if u.provider == provider and u.provider_subject == subject), None)

    def add(self, user: User) -> None:
        if any(u.provider == user.provider and u.provider_subject == user.provider_subject
               for u in self.items.values()):
            raise UserAlreadyExists("같은 제공자 계정이 이미 있다")
        self.items[user.id] = user

    def save(self, user: User) -> None:
        if user.nickname and self.nickname_taken(user.nickname.key, user.id):
            raise NicknameTaken("이미 쓰는 닉네임이다")
        self.items[user.id] = user

    def nickname_taken(self, key: str, except_user_id: UUID) -> bool:
        return any(u.nickname and u.nickname.key == key and u.id != except_user_id for u in self.items.values())

    def delete(self, user_id: UUID) -> None:
        self.items.pop(user_id, None)

    def ids_last_login_before(self, cutoff: datetime) -> list[UUID]:
        return [u.id for u in self.items.values() if u.last_login_at < cutoff]


class FakeSessionStore(SessionStore):
    def __init__(self) -> None:
        self.sessions: dict[str, UUID] = {}

    DAYS = 30

    def create(self, user_id: UUID, now: datetime) -> SessionDto:
        token = f"token-{len(self.sessions) + 1}"
        self.sessions[token] = user_id
        return SessionDto(token=token, expires_at=now + timedelta(days=self.DAYS))

    def revoke(self, token: str) -> None:
        self.sessions.pop(token, None)


class FixedClock(Clock):
    def __init__(self, now: datetime) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value
