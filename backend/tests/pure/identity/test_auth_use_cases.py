"""로그인 유스케이스 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.app.use_cases.auth_use_cases import (
    CompleteLoginService,
    GetMeService,
    LogoutService,
    StartLoginService,
    TokenLoginService,
)
from apps.identity.domain.errors import (
    AccessRestricted,
    InvalidProviderToken,
    OAuthFailed,
    ProviderNotConfigured,
    UnknownProvider,
    UserNotFound,
)
from apps.identity.domain.entities.user import User
from apps.identity.domain.value_objects.provider import Provider
from tests.pure.identity.fakes import (
    FakeAppTokenVerifier,
    FakeOAuth,
    FakeSessionStore,
    FixedClock,
    InMemoryUserRepository,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
SAME_EMAIL = "same@example.com"


class Env:
    def __init__(self) -> None:
        self.google = FakeOAuth("google", {
            "g1": ProviderProfile(subject="g-sub", email=SAME_EMAIL, name="구글 이름"),
            "g2": ProviderProfile(subject="g-sub", email="new@example.com", name="바뀐 이름"),
        })
        self.kakao = FakeOAuth("kakao", {"k1": ProviderProfile(subject="12345", email=SAME_EMAIL, name="카카오")})
        self.providers = {Provider.GOOGLE: self.google, Provider.KAKAO: self.kakao}
        self.users = InMemoryUserRepository()
        self.sessions = FakeSessionStore()
        self.clock = FixedClock(T0)
        self.allowed: frozenset[str] = frozenset()
        self.verifiers = {
            Provider.GOOGLE: FakeAppTokenVerifier({"gid": ProviderProfile(subject="g-sub", email=SAME_EMAIL, name="앱")}),
            Provider.KAKAO: FakeAppTokenVerifier({"kat": ProviderProfile(subject="12345", email=None, name="카카오")}),
        }

    def login(self, provider: str, code: str) -> str:
        return CompleteLoginService(self.providers, self.users, self.sessions, self.clock,
                                    self.allowed).execute(provider, code, "ver")


    def token_login(self, provider: str, token: str):
        return TokenLoginService(self.verifiers, self.users, self.sessions, self.clock,
                                 self.allowed).execute(provider, token)


@pytest.fixture
def env() -> Env:
    return Env()


def test_start_login_uses_provider_url(env):
    url = StartLoginService(env.providers).execute("kakao", "st", "ver")
    assert url == "https://kakao.test/authorize?state=st"
    assert env.kakao.verifiers == ["ver"]  # PKCE code_verifier를 제공자에게 넘긴다


def test_start_login_rejects_unknown_or_unconfigured_provider(env):
    with pytest.raises(UnknownProvider):
        StartLoginService(env.providers).execute("naver", "st", "ver")
    with pytest.raises(ProviderNotConfigured):
        StartLoginService({Provider.GOOGLE: env.google}).execute("kakao", "st", "ver")


def test_first_login_creates_user_and_session(env):
    token = env.login("google", "g1")
    assert env.google.verifiers == ["ver"]  # 토큰 교환에 code_verifier를 넘긴다
    [user] = env.users.items.values()
    assert env.sessions.sessions[token] == user.id
    assert (user.provider, user.provider_subject, user.email, user.name) == (
        Provider.GOOGLE, "g-sub", SAME_EMAIL, "구글 이름")
    assert user.created_at == user.last_login_at == T0


def test_second_login_reuses_user_and_refreshes_profile(env):
    first = env.login("google", "g1")
    env.clock.value = T0 + timedelta(days=1)
    second = env.login("google", "g2")
    [user] = env.users.items.values()
    assert env.sessions.sessions[first] == env.sessions.sessions[second] == user.id
    assert (user.email, user.name) == ("new@example.com", "바뀐 이름")
    assert user.created_at == T0 and user.last_login_at == T0 + timedelta(days=1)


def test_same_email_on_other_provider_is_a_different_user(env):
    google = env.sessions.sessions[env.login("google", "g1")]
    kakao = env.sessions.sessions[env.login("kakao", "k1")]
    assert google != kakao
    assert len(env.users.items) == 2


def test_failed_provider_exchange_creates_nothing(env):
    with pytest.raises(OAuthFailed):
        env.login("google", "bad")
    assert env.users.items == {} and env.sessions.sessions == {}


def test_get_me_and_logout(env):
    token = env.login("kakao", "k1")
    user_id = env.sessions.sessions[token]
    me = GetMeService(env.users).execute(user_id)
    assert (me.id, me.provider, me.name, me.email) == (user_id, "kakao", "카카오", SAME_EMAIL)
    LogoutService(env.sessions).execute(token)
    assert token not in env.sessions.sessions


def test_get_me_for_missing_user(env):
    from uuid import uuid4

    with pytest.raises(UserNotFound):
        GetMeService(env.users).execute(uuid4())


def set_nickname(env: Env, user_id, nickname: str):
    from apps.identity.app.use_cases.auth_use_cases import SetNicknameService

    return SetNicknameService(env.users).execute(user_id, nickname)


def user_of(env: Env, token: str):
    return env.sessions.sessions[token]


def test_new_user_has_no_nickname_until_set(env):
    user_id = user_of(env, env.login("google", "g1"))
    assert GetMeService(env.users).execute(user_id).nickname is None
    dto = set_nickname(env, user_id, "  컷픽_User1 ")
    assert dto.nickname == "컷픽_User1"
    assert GetMeService(env.users).execute(user_id).nickname == "컷픽_User1"


@pytest.mark.parametrize("bad", ["a", "열세글자가넘는닉네임입니다요", "공백 있음", "특수!문자", "", "emoji😀"])
def test_nickname_rules(env, bad):
    from apps.identity.domain.errors import InvalidNickname

    user_id = user_of(env, env.login("google", "g1"))
    with pytest.raises(InvalidNickname):
        set_nickname(env, user_id, bad)


def test_nickname_must_be_unique_ignoring_case(env):
    from apps.identity.domain.errors import NicknameTaken

    google = user_of(env, env.login("google", "g1"))
    kakao = user_of(env, env.login("kakao", "k1"))
    set_nickname(env, google, "CutPick")
    with pytest.raises(NicknameTaken):
        set_nickname(env, kakao, "cutpick")
    assert GetMeService(env.users).execute(kakao).nickname is None
    set_nickname(env, google, "cutpick")  # 자기 닉네임의 대소문자만 바꾸는 건 된다
    assert GetMeService(env.users).execute(google).nickname == "cutpick"


def test_login_keeps_nickname(env):
    user_id = user_of(env, env.login("google", "g1"))
    set_nickname(env, user_id, "닉네임")
    env.login("google", "g2")  # 제공자 이름이 바뀌어도 닉네임은 그대로
    me = GetMeService(env.users).execute(user_id)
    assert me.nickname == "닉네임" and me.name == "바뀐 이름"


def test_concurrent_first_login_reuses_the_winner(env):
    """같은 계정의 첫 로그인 두 요청이 겹쳐 add가 UserAlreadyExists를 내면 먼저 만든 사용자로 로그인한다."""
    winner = User.create(user_id=uuid4(), provider=Provider.GOOGLE, provider_subject="g-sub", email=None,
                         name=None, now=T0)
    lookups = []
    original = env.users.get_by_subject

    def racing(provider, subject):
        found = original(provider, subject)
        lookups.append(found)
        if len(lookups) == 1:  # 처음 조회한 뒤 다른 요청이 먼저 만든다
            env.users.items[winner.id] = winner
        return found

    env.users.get_by_subject = racing
    token = env.login("google", "g1")
    assert env.sessions.sessions[token] == winner.id
    assert len(env.users.items) == 1


def test_token_login_creates_user_and_returns_session_with_user(env):
    result = env.token_login("google", "gid")
    [user] = env.users.items.values()
    assert env.sessions.sessions[result.session_token] == user.id
    assert result.expires_at == T0 + timedelta(days=FakeSessionStore.DAYS)
    assert (result.user.id, result.user.provider, result.user.name, result.user.nickname) == (
        user.id, "google", "앱", None)


def test_token_login_and_web_login_share_the_same_user(env):
    web = env.sessions.sessions[env.login("google", "g1")]
    app = env.token_login("google", "gid")
    assert app.user.id == web and len(env.users.items) == 1
    assert env.users.items[web].name == "앱"  # 로그인마다 제공자 프로필을 새로 적는다


def test_token_login_rejects_invalid_token_and_creates_nothing(env):
    with pytest.raises(InvalidProviderToken):
        env.token_login("kakao", "forged")
    assert env.users.items == {} and env.sessions.sessions == {}


def test_token_login_rejects_unconfigured_or_unknown_provider(env):
    del env.verifiers[Provider.KAKAO]
    with pytest.raises(ProviderNotConfigured):
        env.token_login("kakao", "kat")
    with pytest.raises(UnknownProvider):
        env.token_login("naver", "x")


def test_allowlisted_email_logs_in(env):
    env.allowed = frozenset({SAME_EMAIL})
    assert env.login("google", "g1") in env.sessions.sessions


def test_email_not_in_allowlist_is_rejected_before_user_or_session(env):
    env.allowed = frozenset({"other@example.com"})
    with pytest.raises(AccessRestricted):
        env.login("google", "g1")
    with pytest.raises(AccessRestricted):
        env.token_login("google", "gid")
    assert env.users.items == {} and env.sessions.sessions == {}


def test_account_without_email_is_rejected_when_allowlist_is_set(env):
    env.allowed = frozenset({SAME_EMAIL})
    with pytest.raises(AccessRestricted):
        env.token_login("kakao", "kat")  # 카카오가 이메일을 주지 않았다
    assert env.users.items == {}


def test_allowlist_ignores_case_and_spaces(env):
    env.google.profiles["g1"] = ProviderProfile(subject="g-sub", email="  Same@Example.COM ", name="구글")
    env.allowed = frozenset({SAME_EMAIL})
    assert env.login("google", "g1") in env.sessions.sessions
