"""구글·카카오 어댑터가 제공자 응답을 읽는 방식. 네트워크 대신 httpx.MockTransport를 쓴다."""

import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from apps.identity.adapter.outbound.oauth.google_oauth import GoogleOAuth
from apps.identity.adapter.outbound.oauth.kakao_oauth import KakaoOAuth
from apps.identity.domain.errors import OAuthFailed

REDIRECT = "https://api.test/api/v1/auth/x/callback"
VERIFIER = "v" * 86


def _jwt(claims: dict) -> str:
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{part({'alg': 'RS256'})}.{part(claims)}.sig"


def _google(claims: dict, status: int = 200) -> GoogleOAuth:
    def handle(req: httpx.Request) -> httpx.Response:
        form = parse_qs(req.content.decode())
        assert form["code"] == ["c"] and form["client_secret"] == ["sec"] and form["redirect_uri"] == [REDIRECT]
        assert form["code_verifier"] == [VERIFIER]  # PKCE: 인가 요청의 code_challenge와 짝
        return httpx.Response(status, json={"id_token": _jwt(claims)})
    return GoogleOAuth("cid", "sec", REDIRECT, httpx.Client(transport=httpx.MockTransport(handle)))


def _claims(**kw) -> dict:
    return {"iss": "https://accounts.google.com", "aud": "cid", "exp": time.time() + 60, "sub": "123",
            "email": "a@b.c", "email_verified": True, "name": "이름", **kw}


def test_google_authorize_url():
    url = urlparse(GoogleOAuth("cid", "sec", REDIRECT, httpx.Client()).authorize_url("st", VERIFIER))
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert q["client_id"] == ["cid"] and q["redirect_uri"] == [REDIRECT] and q["state"] == ["st"]
    assert q["scope"] == ["openid email profile"] and q["response_type"] == ["code"]
    # PKCE S256: base64url(sha256(verifier)), 패딩 없음(RFC 7636 4.2)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
    assert q["code_challenge"] == [challenge] and q["code_challenge_method"] == ["S256"]


def test_kakao_authorize_url_has_no_pkce():
    """카카오 공식 REST API 문서에 PKCE 파라미터가 없어 보내지 않는다(2026-12-21 확인)."""
    q = parse_qs(urlparse(KakaoOAuth("rest", "sec", REDIRECT, httpx.Client()).authorize_url("st", VERIFIER)).query)
    assert q["state"] == ["st"] and "code_challenge" not in q


def test_google_profile():
    p = _google(_claims()).fetch_profile("c", VERIFIER)
    assert (p.subject, p.email, p.name) == ("123", "a@b.c", "이름")


def test_google_drops_unverified_email():
    assert _google(_claims(email_verified=False)).fetch_profile("c", VERIFIER).email is None


@pytest.mark.parametrize("claims, status", [
    (_claims(aud="other"), 200),
    (_claims(iss="https://evil.test"), 200),
    (_claims(exp=time.time() - 1), 200),
    (_claims(), 400),
])
def test_google_rejects_bad_tokens(claims, status):
    with pytest.raises(OAuthFailed):
        _google(claims, status).fetch_profile("c", VERIFIER)


def _kakao(me: dict, token_status: int = 200) -> KakaoOAuth:
    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.host == "kauth.kakao.com":
            form = parse_qs(req.content.decode())
            assert form["client_secret"] == ["sec"] and form["grant_type"] == ["authorization_code"]
            assert "code_verifier" not in form
            return httpx.Response(token_status, json={"access_token": "at"})
        assert req.headers["authorization"] == "Bearer at"
        return httpx.Response(200, json=me)
    return KakaoOAuth("rest", "sec", REDIRECT, httpx.Client(transport=httpx.MockTransport(handle)))


def test_kakao_profile():
    me = {"id": 777, "kakao_account": {"email": "k@k.k", "is_email_valid": True, "is_email_verified": True,
                                       "profile": {"nickname": "닉"}}}
    p = _kakao(me).fetch_profile("c", VERIFIER)
    assert (p.subject, p.email, p.name) == ("777", "k@k.k", "닉")


def test_kakao_without_email_consent():
    p = _kakao({"id": 1, "kakao_account": {"profile": {"nickname": "닉"}}}).fetch_profile("c", VERIFIER)
    assert p.email is None and p.subject == "1"


def test_kakao_token_failure():
    with pytest.raises(OAuthFailed):
        _kakao({"id": 1}, token_status=401).fetch_profile("c", VERIFIER)


def _raw(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("body", [
    ["not", "a", "dict"],
    {"id_token": _jwt(["list"])},
    {"id_token": _jwt({k: v for k, v in _claims().items() if k != "sub"})},
    {"id_token": _jwt(_claims(exp="soon"))},
])
def test_google_malformed_responses_are_oauth_failed(body):
    g = GoogleOAuth("cid", "sec", REDIRECT, _raw(lambda req: httpx.Response(200, json=body)))
    with pytest.raises(OAuthFailed):
        g.fetch_profile("c", VERIFIER)


@pytest.mark.parametrize("me", [["list"], {"id": 1, "kakao_account": "text"}, {"id": 1, "kakao_account": {"profile": "x"}}])
def test_kakao_malformed_responses_are_oauth_failed(me):
    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.host == "kauth.kakao.com":
            return httpx.Response(200, json={"access_token": "at"})
        return httpx.Response(200, json=me)
    with pytest.raises(OAuthFailed):
        KakaoOAuth("rest", "sec", REDIRECT, _raw(handle)).fetch_profile("c", VERIFIER)


def test_kakao_token_body_not_dict():
    k = KakaoOAuth("rest", "sec", REDIRECT, _raw(lambda req: httpx.Response(200, json=["x"])))
    with pytest.raises(OAuthFailed):
        k.fetch_profile("c", VERIFIER)
