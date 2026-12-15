"""identity BC 조립."""

from functools import lru_cache
from typing import Annotated

import httpx
from fastapi import Depends

from apps.identity.adapter.outbound.clock.system_clock import SystemClock
from apps.identity.adapter.outbound.oauth.google_app_token import GoogleAppToken
from apps.identity.adapter.outbound.oauth.google_oauth import GoogleOAuth
from apps.identity.adapter.outbound.oauth.kakao_app_token import KakaoAppToken
from apps.identity.adapter.outbound.oauth.kakao_oauth import KakaoOAuth
from apps.identity.adapter.outbound.repositories.sqlalchemy_user_repository import SqlAlchemyUserRepository
from apps.identity.adapter.outbound.session.core_session_store import CoreSessionStore
from apps.identity.app.ports.input.auth_use_cases import (
    CompleteLogin,
    GetMe,
    Logout,
    SetNickname,
    StartLogin,
    TokenLogin,
)
from apps.identity.app.ports.output.app_token_verifier import AppTokenVerifier, TokenVerifiers
from apps.identity.app.ports.output.clock import Clock
from apps.identity.app.ports.output.oauth_provider import OAuthProvider, Providers
from apps.identity.app.use_cases.auth_use_cases import (
    CompleteLoginService,
    GetMeService,
    LogoutService,
    SetNicknameService,
    StartLoginService,
    TokenLoginService,
)
from apps.identity.domain.value_objects.provider import Provider
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import SessionDep
from core.matrix.grid_zion_session_manager import (  # noqa: F401  inbound가 쓰도록 다시 내보낸다
    CurrentUserIdDep,
    clear_session_cookie,
    session_token,
    set_session_cookie,
)

CALLBACK_PATH = "/api/v1/auth/{provider}/callback"


@lru_cache(maxsize=1)
def _http() -> httpx.Client:
    return httpx.Client(timeout=10)


def get_providers() -> Providers:
    """client id·secret이 설정된 제공자만 켠다."""
    s = get_settings()
    base = s.public_api_base_url.rstrip("/")
    providers: dict[Provider, OAuthProvider] = {}
    if s.google_client_id and s.google_client_secret.get_secret_value():
        providers[Provider.GOOGLE] = GoogleOAuth(
            s.google_client_id, s.google_client_secret.get_secret_value(),
            base + CALLBACK_PATH.format(provider="google"), _http(),
        )
    if s.kakao_client_id and s.kakao_client_secret.get_secret_value():
        providers[Provider.KAKAO] = KakaoOAuth(
            s.kakao_client_id, s.kakao_client_secret.get_secret_value(),
            base + CALLBACK_PATH.format(provider="kakao"), _http(),
        )
    return providers


def get_token_verifiers() -> TokenVerifiers:
    """앱 설정(구글 클라이언트 ID 목록, 카카오 앱 ID)이 있는 제공자만 켠다."""
    s = get_settings()
    verifiers: dict[Provider, AppTokenVerifier] = {}
    if s.google_app_client_id_list:
        verifiers[Provider.GOOGLE] = GoogleAppToken(s.google_app_client_id_list, _http())
    if s.kakao_app_id.strip():
        verifiers[Provider.KAKAO] = KakaoAppToken(s.kakao_app_id.strip(), _http())
    return verifiers


def get_clock() -> Clock:
    return SystemClock()


def get_frontend_url() -> str:
    return get_settings().frontend_url


def get_secure_cookies() -> bool:
    return get_settings().secure_cookies


ProvidersDep = Annotated[Providers, Depends(get_providers)]


def get_start_login(providers: ProvidersDep) -> StartLogin:
    return StartLoginService(providers)


def get_complete_login(session: SessionDep, providers: ProvidersDep,
                       clock: Annotated[Clock, Depends(get_clock)]) -> CompleteLogin:
    return CompleteLoginService(providers, SqlAlchemyUserRepository(session), CoreSessionStore(session), clock,
                                get_settings().allowed_email_set)


def get_token_login(session: SessionDep, verifiers: Annotated[TokenVerifiers, Depends(get_token_verifiers)],
                    clock: Annotated[Clock, Depends(get_clock)]) -> TokenLogin:
    return TokenLoginService(verifiers, SqlAlchemyUserRepository(session), CoreSessionStore(session), clock,
                             get_settings().allowed_email_set)


def get_get_me(session: SessionDep) -> GetMe:
    return GetMeService(SqlAlchemyUserRepository(session))


def get_set_nickname(session: SessionDep) -> SetNickname:
    return SetNicknameService(SqlAlchemyUserRepository(session))


def get_logout(session: SessionDep) -> Logout:
    return LogoutService(CoreSessionStore(session))
