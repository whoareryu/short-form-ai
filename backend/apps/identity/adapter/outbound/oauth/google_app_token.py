"""구글 앱 ID 토큰 검증. 서명·만료는 구글 tokeninfo가 확인하고, 대상·발급자·만료는 여기서 다시 본다."""

import time
from collections.abc import Iterable

import httpx

from apps.identity.adapter.outbound.oauth.google_oauth import ISSUERS
from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.app.ports.output.app_token_verifier import AppTokenVerifier
from apps.identity.domain.errors import InvalidProviderToken, OAuthFailed

TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"


class GoogleAppToken(AppTokenVerifier):
    def __init__(self, client_ids: Iterable[str], http: httpx.Client) -> None:
        self._client_ids = frozenset(client_ids)  # 웹·iOS·Android 클라이언트 ID가 다를 수 있다
        self._http = http

    def verify(self, token: str) -> ProviderProfile:
        try:
            res = self._http.get(TOKENINFO_URL, params={"id_token": token})
            if res.status_code >= 500:
                raise OAuthFailed(f"구글 tokeninfo 오류({res.status_code})")
            info = res.json() if res.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as e:
            raise OAuthFailed("구글 tokeninfo 요청 실패") from e
        if not isinstance(info, dict):
            raise InvalidProviderToken("구글 ID 토큰이 유효하지 않다")
        if info.get("aud") not in self._client_ids:
            raise InvalidProviderToken("우리 앱이 받은 구글 ID 토큰이 아니다")
        if info.get("iss") not in ISSUERS:
            raise InvalidProviderToken("구글 ID 토큰의 발급자가 다르다")
        try:
            exp = int(info.get("exp"))  # tokeninfo는 숫자를 문자열로 준다
        except (TypeError, ValueError):
            raise InvalidProviderToken("구글 ID 토큰의 만료 시각을 읽지 못했다") from None
        if exp <= time.time():
            raise InvalidProviderToken("구글 ID 토큰이 만료됐다")
        sub = info.get("sub")
        if not isinstance(sub, str) or not sub:
            raise InvalidProviderToken("구글 ID 토큰에 사용자 ID가 없다")
        verified = info.get("email_verified") in (True, "true")
        return ProviderProfile(subject=sub, email=_text(info.get("email")) if verified else None,
                               name=_text(info.get("name")))


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None
