"""앱 토큰 검증 어댑터(구글 tokeninfo, 카카오 access_token_info). 네트워크 대신 httpx.MockTransport를 쓴다."""

import time

import httpx
import pytest

from apps.identity.adapter.outbound.oauth.google_app_token import GoogleAppToken
from apps.identity.adapter.outbound.oauth.kakao_app_token import KakaoAppToken
from apps.identity.domain.errors import InvalidProviderToken, OAuthFailed

APP_IDS = ["web-cid", "ios-cid", "android-cid"]


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _info(**kw) -> dict:
    """tokeninfo 응답. 구글은 숫자·불리언도 문자열로 준다."""
    return {"iss": "https://accounts.google.com", "aud": "ios-cid", "exp": str(int(time.time()) + 600),
            "sub": "g-123", "email": "a@b.c", "email_verified": "true", "name": "이름", **kw}


def _google(body: object, status: int = 200) -> GoogleAppToken:
    def handle(req: httpx.Request) -> httpx.Response:
        assert str(req.url).startswith("https://oauth2.googleapis.com/tokeninfo")
        assert req.url.params["id_token"] == "idt"
        return httpx.Response(status, json=body)
    return GoogleAppToken(APP_IDS, _client(handle))


def test_google_accepts_any_configured_client_id():
    for aud in APP_IDS:
        p = _google(_info(aud=aud)).verify("idt")
        assert (p.subject, p.email, p.name) == ("g-123", "a@b.c", "이름")


def test_google_accepts_issuer_without_scheme_and_bool_email_verified():
    p = _google(_info(iss="accounts.google.com", email_verified=True)).verify("idt")
    assert p.email == "a@b.c"


def test_google_drops_unverified_email():
    assert _google(_info(email_verified="false")).verify("idt").email is None


@pytest.mark.parametrize("body, status", [
    (_info(aud="someone-elses-cid"), 200),  # 다른 앱이 받은 토큰
    (_info(iss="https://evil.example.com"), 200),
    (_info(exp=str(int(time.time()) - 1)), 200),  # 만료
    (_info(exp="soon"), 200),
    ({k: v for k, v in _info().items() if k != "sub"}, 200),
    ({k: v for k, v in _info().items() if k != "exp"}, 200),
    (["not", "a", "dict"], 200),
    ({"error": "invalid_token"}, 400),  # 서명이 틀리거나 구글이 만료로 본 토큰
])
def test_google_rejects_bad_tokens(body, status):
    with pytest.raises(InvalidProviderToken):
        _google(body, status).verify("idt")


def test_google_network_error_is_oauth_failed():
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")
    with pytest.raises(OAuthFailed):
        GoogleAppToken(APP_IDS, _client(boom)).verify("idt")


def test_google_server_error_is_oauth_failed():
    with pytest.raises(OAuthFailed):
        _google({}, 500).verify("idt")


ME = {"id": 777, "kakao_account": {"email": "k@k.k", "is_email_valid": True, "is_email_verified": True,
                                   "profile": {"nickname": "닉"}}}


def _kakao(info: object, me: object = ME, info_status: int = 200) -> KakaoAppToken:
    def handle(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer kat"
        if req.url.path == "/v1/user/access_token_info":
            return httpx.Response(info_status, json=info)
        assert req.url.path == "/v2/user/me"
        return httpx.Response(200, json=me)
    return KakaoAppToken("1234", _client(handle))


def test_kakao_profile_for_our_app():
    p = _kakao({"id": 777, "app_id": 1234, "expires_in": 100}).verify("kat")
    assert (p.subject, p.email, p.name) == ("777", "k@k.k", "닉")


@pytest.mark.parametrize("info, status", [
    ({"id": 777, "app_id": 9999, "expires_in": 100}, 200),  # 다른 앱의 토큰
    ({"id": 777, "expires_in": 100}, 200),
    ({"id": 778, "app_id": 1234, "expires_in": 100}, 200),  # 토큰 주인과 사용자 정보가 다르다
    (["x"], 200),
    ({"msg": "this access token does not exist", "code": -401}, 401),
    ({"msg": "invalid", "code": -2}, 400),
])
def test_kakao_rejects_bad_tokens(info, status):
    with pytest.raises(InvalidProviderToken):
        _kakao(info, info_status=status).verify("kat")


def test_kakao_server_error_is_oauth_failed():
    with pytest.raises(OAuthFailed):
        _kakao({}, info_status=500).verify("kat")


def test_kakao_network_error_is_oauth_failed():
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")
    with pytest.raises(OAuthFailed):
        KakaoAppToken("1234", _client(boom)).verify("kat")
