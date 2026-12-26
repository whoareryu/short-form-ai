"""로그인 API 흐름 테스트. 제공자는 가짜로 바꾸고 DB·쿠키·리다이렉트는 실제로 돈다."""

from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from sqlalchemy import select

from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from apps.identity.dependencies.identity_dependencies import (
    get_frontend_url,
    get_providers,
    get_secure_cookies,
    get_token_verifiers,
)
from apps.identity.domain.value_objects.provider import Provider
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session
from core.matrix.grid_zion_session_manager import SESSION_COOKIE
from main import app
from tests.pure.identity.fakes import FakeAppTokenVerifier, FakeOAuth

FRONT = "https://front.test"
AUTH = "/api/v1/auth"
SAME = "same@example.com"


@pytest.fixture
def providers():
    return {
        Provider.GOOGLE: FakeOAuth("google", {"g": ProviderProfile(subject="g-sub", email=SAME, name="구글")}),
        Provider.KAKAO: FakeOAuth("kakao", {"k": ProviderProfile(subject="777", email=SAME, name="카카오")}),
    }


@pytest.fixture
def client(db_session, providers):
    app.dependency_overrides.update({
        get_session: lambda: db_session,
        get_providers: lambda: providers,
        get_frontend_url: lambda: FRONT,
    })
    # https로 요청한다: .env의 PUBLIC_API_BASE_URL이 https면 쿠키가 Secure라 http 클라이언트는 다시 보내지 않는다
    yield TestClient(app, base_url="https://testserver", follow_redirects=False)
    app.dependency_overrides.clear()


def start(client: TestClient, provider: str, next_path: str = "/") -> str:
    res = client.get(f"{AUTH}/{provider}/login", params={"next": next_path})
    assert res.status_code == 302
    return parse_qs(urlparse(res.headers["location"]).query)["state"][0]


def finish(client: TestClient, provider: str, code: str, state: str):
    return client.get(f"{AUTH}/{provider}/callback", params={"code": code, "state": state})


def test_login_flow_sets_session_and_me(client):
    state = start(client, "google", "/projects/abc")
    res = finish(client, "google", "g", state)
    assert res.status_code == 302 and res.headers["location"] == f"{FRONT}/projects/abc"
    cookie = res.headers["set-cookie"]
    assert SESSION_COOKIE in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    me = client.get(f"{AUTH}/me")
    assert me.status_code == 200
    assert me.json()["provider"] == "google" and me.json()["name"] == "구글" and me.json()["email"] == SAME


@pytest.mark.parametrize("code, expected", [("g", True), ("k", False), ("n", False)])
def test_me_tells_whether_admin(client, providers, monkeypatch, code, expected):
    # 관리자 판정은 ADMIN_EMAILS와 같다(대소문자·공백 무시, 이메일 없는 계정은 아니다). 목록 자체는 내보내지 않는다
    monkeypatch.setattr(get_settings(), "admin_emails", " Same@Example.com ")
    providers[Provider.KAKAO].profiles["k"] = ProviderProfile(subject="777", email="member@example.com", name=None)
    providers[Provider.KAKAO].profiles["n"] = ProviderProfile(subject="778", email=None, name=None)
    provider = "google" if code == "g" else "kakao"
    finish(client, provider, code, start(client, provider))
    me = client.get(f"{AUTH}/me")
    assert me.status_code == 200 and me.json()["is_admin"] is expected
    assert "admin_emails" not in me.text and "Same@Example.com" not in me.text


def test_logout_ends_session(client):
    finish(client, "kakao", "k", start(client, "kakao"))
    token = client.cookies.get(SESSION_COOKIE)
    assert client.post(f"{AUTH}/logout").status_code == 204
    client.cookies.set(SESSION_COOKIE, token)  # 지운 쿠키를 다시 보내도 세션은 없다
    assert client.get(f"{AUTH}/me").status_code == 401


def test_me_without_session(client):
    res = client.get(f"{AUTH}/me")
    assert res.status_code == 401 and res.json()["error"] == "Unauthenticated"


def test_same_email_on_two_providers_are_two_users(client):
    finish(client, "google", "g", start(client, "google"))
    google = client.get(f"{AUTH}/me").json()["id"]
    finish(client, "kakao", "k", start(client, "kakao"))
    kakao = client.get(f"{AUTH}/me").json()["id"]
    assert google != kakao


@pytest.mark.parametrize("case, expected", [
    ("state_mismatch", "expired"),
    ("no_state_cookie", "expired"),
    ("denied", "cancelled"),
    ("bad_code", "failed"),
])
def test_callback_failures_redirect_to_login(client, case, expected):
    state = start(client, "google", "/projects/x")
    if case == "state_mismatch":
        res = finish(client, "google", "g", "other")
    elif case == "no_state_cookie":
        client.cookies.clear()
        res = finish(client, "google", "g", state)
    elif case == "denied":
        res = client.get(f"{AUTH}/google/callback", params={"error": "access_denied", "state": state})
    else:
        res = finish(client, "google", "bad", state)
    assert res.status_code == 302
    location = res.headers["location"]
    assert location.startswith(f"{FRONT}/login?error={expected}")
    assert SESSION_COOKIE not in client.cookies
    if case != "no_state_cookie":
        assert "next=/projects/x" in location


VERIFIER_COOKIE = "cutpick_oauth_verifier"


def test_login_sets_pkce_verifier_cookie(client, providers):
    app.dependency_overrides[get_secure_cookies] = lambda: True
    res = client.get(f"{AUTH}/google/login")
    cookies = [c for c in res.headers.get_list("set-cookie") if c.startswith(VERIFIER_COOKIE + "=")]
    assert len(cookies) == 1
    attrs = cookies[0].lower()
    assert "httponly" in attrs and "secure" in attrs and "samesite=lax" in attrs
    assert "max-age=600" in attrs and "path=/api/v1/auth" in attrs
    verifier = client.cookies.get(VERIFIER_COOKIE)
    assert verifier and len(verifier) >= 43  # RFC 7636: 43~128자
    assert providers[Provider.GOOGLE].verifiers == [verifier]  # 인가 주소의 code_challenge 재료


def test_callback_sends_verifier_and_clears_cookie(client, providers):
    state = start(client, "google")
    verifier = client.cookies.get(VERIFIER_COOKIE)
    res = finish(client, "google", "g", state)
    assert res.status_code == 302 and res.headers["location"] == f"{FRONT}/"
    assert providers[Provider.GOOGLE].verifiers == [verifier, verifier]  # 토큰 교환에 같은 값
    cleared = [c for c in res.headers.get_list("set-cookie") if c.startswith(VERIFIER_COOKIE + "=")]
    assert cleared and "max-age=0" in cleared[0].lower()
    assert VERIFIER_COOKIE not in client.cookies


def test_callback_without_verifier_fails(client, providers):
    state = start(client, "google", "/projects/x")
    client.cookies.delete(VERIFIER_COOKIE, path="/api/v1/auth")
    res = finish(client, "google", "g", state)
    assert res.headers["location"].startswith(f"{FRONT}/login?error=expired")
    assert len(providers[Provider.GOOGLE].verifiers) == 1  # 토큰 교환을 하지 않는다
    assert SESSION_COOKIE not in client.cookies


def test_login_ignores_external_next(client):
    state = start(client, "google", "//evil.example.com")
    assert finish(client, "google", "g", state).headers["location"] == f"{FRONT}/"


def test_unconfigured_provider_redirects_with_failed(client, providers):
    del providers[Provider.KAKAO]
    res = client.get(f"{AUTH}/kakao/login")
    assert res.status_code == 302 and res.headers["location"].startswith(f"{FRONT}/login?error=failed")


def test_unknown_provider_is_rejected(client):
    assert client.get(f"{AUTH}/naver/login").status_code == 422


def login_as(client: TestClient, provider: str, code: str) -> None:
    client.cookies.clear()
    finish(client, provider, code, start(client, provider))


def test_nickname_flow(client):
    login_as(client, "google", "g")
    assert client.get(f"{AUTH}/me").json()["nickname"] is None
    res = client.put(f"{AUTH}/me/nickname", json={"nickname": "컷픽왕"})
    assert res.status_code == 200 and res.json()["nickname"] == "컷픽왕"
    assert client.get(f"{AUTH}/me").json()["nickname"] == "컷픽왕"


def test_nickname_errors(client):
    login_as(client, "google", "g")
    assert client.put(f"{AUTH}/me/nickname", json={"nickname": "Taken_1"}).status_code == 200
    bad = client.put(f"{AUTH}/me/nickname", json={"nickname": "a b"})
    assert bad.status_code == 422 and bad.json()["error"] == "InvalidNickname"
    login_as(client, "kakao", "k")
    taken = client.put(f"{AUTH}/me/nickname", json={"nickname": "taken_1"})
    assert taken.status_code == 409 and taken.json()["error"] == "NicknameTaken"
    assert client.get(f"{AUTH}/me").json()["nickname"] is None  # 실패해도 세션·사용자는 그대로


def test_nickname_requires_login(client):
    res = client.put(f"{AUTH}/me/nickname", json={"nickname": "누구"})
    assert res.status_code == 401


def test_login_with_non_ascii_next_falls_back_to_root(client):
    state = start(client, "google", "/프로젝트")  # 쿠키에 담을 수 없는 값이면 500 대신 /로 돌아온다
    assert finish(client, "google", "g", state).headers["location"] == f"{FRONT}/"


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_bearer_token_authenticates_without_cookie(client):
    login_as(client, "google", "g")
    token = client.cookies.get(SESSION_COOKIE)
    client.cookies.clear()
    res = client.get(f"{AUTH}/me", headers=_bearer(token))
    assert res.status_code == 200 and res.json()["provider"] == "google"
    assert client.get(f"{AUTH}/me", headers={"Authorization": f"bearer {token}"}).status_code == 200


@pytest.mark.parametrize("header", ["Bearer forged-token", "Bearer ", "Basic abc", "forged-token"])
def test_forged_or_malformed_bearer_is_401(client, header):
    res = client.get(f"{AUTH}/me", headers={"Authorization": header})
    assert res.status_code == 401 and res.json()["error"] == "Unauthenticated"


def test_cookie_wins_over_bearer(client):
    login_as(client, "kakao", "k")
    kakao_token = client.cookies.get(SESSION_COOKIE)
    login_as(client, "google", "g")  # 쿠키는 google 세션
    res = client.get(f"{AUTH}/me", headers=_bearer(kakao_token))
    assert res.json()["provider"] == "google"


def test_logout_with_bearer_revokes_that_session(client):
    login_as(client, "google", "g")
    token = client.cookies.get(SESSION_COOKIE)
    client.cookies.clear()
    assert client.get(f"{AUTH}/me", headers=_bearer(token)).status_code == 200
    assert client.post(f"{AUTH}/logout", headers=_bearer(token)).status_code == 204
    assert client.get(f"{AUTH}/me", headers=_bearer(token)).status_code == 401


@pytest.fixture
def verifiers(client):
    """앱 토큰 검증은 가짜로 바꾼다. 웹 콜백과 같은 구글 계정(g-sub)을 쓴다."""
    found = {
        Provider.GOOGLE: FakeAppTokenVerifier({"gid": ProviderProfile(subject="g-sub", email=SAME, name="구글")}),
        Provider.KAKAO: FakeAppTokenVerifier({"kat": ProviderProfile(subject="777", email=None, name="카카오")}),
    }
    app.dependency_overrides[get_token_verifiers] = lambda: found
    return found


def test_token_login_returns_session_token_without_cookie(client, verifiers):
    res = client.post(f"{AUTH}/google/token", json={"token": "gid"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"session_token", "expires_at", "user"}
    assert body["user"]["provider"] == "google" and body["user"]["email"] == SAME
    assert "set-cookie" not in res.headers and res.headers["cache-control"] == "no-store"
    me = client.get(f"{AUTH}/me", headers=_bearer(body["session_token"]))
    assert me.status_code == 200 and me.json()["id"] == body["user"]["id"]


def test_token_login_and_web_login_are_the_same_user(client, verifiers):
    login_as(client, "google", "g")
    web = client.get(f"{AUTH}/me").json()["id"]
    assert client.post(f"{AUTH}/google/token", json={"token": "gid"}).json()["user"]["id"] == web


def test_token_login_rejects_invalid_token(client, verifiers):
    res = client.post(f"{AUTH}/kakao/token", json={"token": "forged"})
    assert res.status_code == 401 and res.json()["error"] == "InvalidProviderToken"


def test_token_login_unconfigured_provider_is_503(client, verifiers):
    del verifiers[Provider.KAKAO]
    res = client.post(f"{AUTH}/kakao/token", json={"token": "kat"})
    assert res.status_code == 503 and res.json()["error"] == "ProviderNotConfigured"


@pytest.mark.parametrize("path, body", [
    ("naver/token", {"token": "x"}),
    ("google/token", {}),
    ("google/token", {"token": ""}),
    ("google/token", {"token": "x" * 4097}),
    ("google/token", {"token": "gid", "extra": 1}),
])
def test_token_login_validation(client, verifiers, path, body):
    assert client.post(f"{AUTH}/{path}", json=body).status_code == 422


# 개발 중 접근 제한(ALLOWED_EMAILS). 설정 객체 값을 테스트 동안만 바꾼다
@pytest.fixture
def allow(monkeypatch):
    return lambda value: monkeypatch.setattr(get_settings(), "allowed_emails", value)


def _users(db_session) -> list[str]:
    return list(db_session.scalars(select(UserOrm.provider_subject)))


def test_allowlisted_email_logs_in_ignoring_case_and_spaces(client, allow):
    allow(" Other@example.com ,  SAME@Example.COM ")
    res = finish(client, "google", "g", start(client, "google", "/projects/a"))
    assert res.headers["location"] == f"{FRONT}/projects/a"
    assert client.get(f"{AUTH}/me").json()["email"] == SAME


def test_web_login_outside_allowlist_redirects_without_session_or_user(client, allow, db_session):
    allow("other@example.com")
    res = finish(client, "kakao", "k", start(client, "kakao", "/projects/a"))
    assert res.status_code == 302
    assert res.headers["location"].startswith(f"{FRONT}/login?error=access_restricted")
    assert SESSION_COOKIE not in client.cookies
    assert "777" not in _users(db_session)


def test_token_login_outside_allowlist_is_403_without_user(client, verifiers, allow, db_session):
    allow("other@example.com")
    res = client.post(f"{AUTH}/google/token", json={"token": "gid"})
    assert res.status_code == 403 and res.json()["error"] == "access_restricted"
    assert "g-sub" not in _users(db_session)


def test_account_without_email_is_rejected_when_allowlist_is_set(client, verifiers, allow, db_session):
    allow(SAME)
    res = client.post(f"{AUTH}/kakao/token", json={"token": "kat"})  # 카카오가 이메일을 주지 않았다
    assert res.status_code == 403 and res.json()["error"] == "access_restricted"
    assert "777" not in _users(db_session)


def test_existing_session_outside_allowlist_is_403_but_can_log_out(client, allow):
    login_as(client, "google", "g")  # 제한이 없을 때 로그인했다
    allow("other@example.com")
    me = client.get(f"{AUTH}/me")
    assert me.status_code == 403 and me.json()["error"] == "access_restricted"
    assert client.put(f"{AUTH}/me/nickname", json={"nickname": "컷픽왕"}).status_code == 403
    assert client.post(f"{AUTH}/logout").status_code == 204
    assert client.get(f"{AUTH}/me").status_code == 401


def test_existing_session_in_allowlist_still_works(client, allow):
    login_as(client, "google", "g")
    allow(SAME.upper())
    assert client.get(f"{AUTH}/me").status_code == 200
