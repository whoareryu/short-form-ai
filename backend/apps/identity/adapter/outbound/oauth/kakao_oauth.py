"""카카오 OAuth 구현."""

from urllib.parse import urlencode

import httpx

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.app.ports.output.oauth_provider import OAuthProvider
from apps.identity.domain.errors import OAuthFailed

AUTHORIZE_URL = "https://kauth.kakao.com/oauth/authorize"
TOKEN_URL = "https://kauth.kakao.com/oauth/token"
PROFILE_URL = "https://kapi.kakao.com/v2/user/me"


class KakaoOAuth(OAuthProvider):
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, http: httpx.Client) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._http = http

    # code_verifier는 쓰지 않는다. 카카오 공식 REST API 문서에 PKCE 파라미터가 없다(2026-12-21 확인)
    def authorize_url(self, state: str, code_verifier: str) -> str:
        # scope를 적지 않는다. 동의항목은 카카오 콘솔 설정을 따른다(설정하지 않은 항목을 적으면 오류가 난다)
        return AUTHORIZE_URL + "?" + urlencode({
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "state": state,
        })

    def fetch_profile(self, code: str, code_verifier: str) -> ProviderProfile:
        try:
            token = self._http.post(TOKEN_URL, data={
                "grant_type": "authorization_code",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "redirect_uri": self._redirect_uri,
                "code": code,
            })
            body = token.json() if token.status_code == 200 else {}
            access = body.get("access_token") if isinstance(body, dict) else None
            if not isinstance(access, str):
                raise OAuthFailed(f"카카오 토큰 요청 실패({token.status_code})")
            me = self._http.get(PROFILE_URL, headers={"Authorization": f"Bearer {access}"})
            body = me.json() if me.status_code == 200 else {}
        except (httpx.HTTPError, ValueError) as e:
            raise OAuthFailed("카카오 요청 실패") from e
        if not isinstance(body, dict) or body.get("id") in (None, ""):
            raise OAuthFailed(f"카카오 사용자 정보 요청 실패({me.status_code})")
        return profile_from_me(body)


def profile_from_me(body: dict) -> ProviderProfile:
    """`/v2/user/me` 응답(id가 있는 dict)을 읽는다. 웹 콜백과 앱 토큰 로그인이 같이 쓴다."""
    account = body.get("kakao_account") or {}
    if not isinstance(account, dict):
        raise OAuthFailed("카카오 사용자 정보 형식이 다르다")
    profile = account.get("profile") or {}
    if not isinstance(profile, dict):
        raise OAuthFailed("카카오 사용자 정보 형식이 다르다")
    email_ok = account.get("is_email_valid") is True and account.get("is_email_verified") is True
    return ProviderProfile(
        subject=str(body["id"]),
        email=_text(account.get("email")) if email_ok else None,
        name=_text(profile.get("nickname")),
    )


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
