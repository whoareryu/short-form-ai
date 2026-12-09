"""카카오 앱 액세스 토큰 검증. 토큰이 우리 앱(app_id) 것인지 본 뒤 사용자 정보를 받는다."""

import httpx

from apps.identity.adapter.outbound.oauth.kakao_oauth import PROFILE_URL, profile_from_me
from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.app.ports.output.app_token_verifier import AppTokenVerifier
from apps.identity.domain.errors import InvalidProviderToken, OAuthFailed

TOKEN_INFO_URL = "https://kapi.kakao.com/v1/user/access_token_info"


class KakaoAppToken(AppTokenVerifier):
    def __init__(self, app_id: str, http: httpx.Client) -> None:
        self._app_id = app_id  # 카카오 콘솔의 숫자 앱 ID
        self._http = http

    def _get(self, url: str, token: str) -> object:
        try:
            res = self._http.get(url, headers={"Authorization": f"Bearer {token}"})
            if res.status_code >= 500:
                raise OAuthFailed(f"카카오 오류({res.status_code})")
            return res.json() if res.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as e:
            raise OAuthFailed("카카오 요청 실패") from e

    def verify(self, token: str) -> ProviderProfile:
        info = self._get(TOKEN_INFO_URL, token)
        if not isinstance(info, dict):
            raise InvalidProviderToken("카카오 액세스 토큰이 유효하지 않다")
        if str(info.get("app_id")) != self._app_id:
            raise InvalidProviderToken("우리 앱이 받은 카카오 토큰이 아니다")
        me = self._get(PROFILE_URL, token)
        if not isinstance(me, dict) or me.get("id") in (None, ""):
            raise InvalidProviderToken("카카오 사용자 정보를 받지 못했다")
        if str(me["id"]) != str(info.get("id")):
            raise InvalidProviderToken("카카오 토큰 주인과 사용자 정보가 다르다")
        return profile_from_me(me)
