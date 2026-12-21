"""구글 OAuth(OpenID Connect) 구현."""

import base64
import hashlib
import json
import time
from urllib.parse import urlencode

import httpx

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.app.ports.output.oauth_provider import OAuthProvider
from apps.identity.domain.errors import OAuthFailed

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")


def _claims(id_token: str) -> dict:
    """서명은 보지 않는다. 토큰 엔드포인트에서 TLS로 직접 받은 값이라서다(OIDC Core 3.1.3.7)."""
    try:
        payload = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError) as e:
        raise OAuthFailed("구글 id_token을 읽지 못했다") from e


class GoogleOAuth(OAuthProvider):
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, http: httpx.Client) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._http = http

    def authorize_url(self, state: str, code_verifier: str) -> str:
        # PKCE S256(RFC 7636 4.2): 가로챈 code만으로는 토큰을 받지 못한다
        challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).rstrip(b"=").decode()
        return AUTHORIZE_URL + "?" + urlencode({
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })

    def fetch_profile(self, code: str, code_verifier: str) -> ProviderProfile:
        try:
            res = self._http.post(TOKEN_URL, data={
                "code": code,
                "code_verifier": code_verifier,
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "redirect_uri": self._redirect_uri,
                "grant_type": "authorization_code",
            })
            body = res.json() if res.status_code == 200 else {}
            id_token = body.get("id_token") if isinstance(body, dict) else None
        except (httpx.HTTPError, ValueError) as e:
            raise OAuthFailed("구글 토큰 요청 실패") from e
        if not isinstance(id_token, str):
            raise OAuthFailed(f"구글 토큰 요청 실패({res.status_code})")
        claims = _claims(id_token)
        if not isinstance(claims, dict) or not claims.get("sub"):
            raise OAuthFailed("구글 id_token 형식이 다르다")
        if claims.get("iss") not in ISSUERS or claims.get("aud") != self._client_id:
            raise OAuthFailed("구글 id_token의 발급자나 대상이 다르다")
        exp = claims.get("exp")
        if not isinstance(exp, (int, float)) or exp <= time.time():
            raise OAuthFailed("구글 id_token이 만료됐다")
        return ProviderProfile(
            subject=str(claims["sub"]),
            email=_text(claims.get("email")) if claims.get("email_verified") is True else None,
            name=_text(claims.get("name")),
        )


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
