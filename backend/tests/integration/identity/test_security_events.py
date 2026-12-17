"""로그인 보안 이벤트가 방문 로그(access_logs.event)에 남는지(docs/design/admin-dashboard.md 4.1).

identity 라우터는 request.state에 이벤트만 적고, core 미들웨어가 그 값을 읽어 기록한다.
"""

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.dependencies.identity_dependencies import get_frontend_url, get_providers, get_token_verifiers
from apps.identity.domain.value_objects.provider import Provider
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session, get_session_factory
from core.matrix.grid_operator_access_log_manager import email_detail
from main import app
from tests.pure.identity.fakes import FakeAppTokenVerifier, FakeOAuth

AUTH = "/api/v1/auth"
KEY = "test-ip-key"
EMAIL = "Stranger@Example.com"


@pytest.fixture
def ua():
    marker = f"security-event-test/{uuid4()}"
    yield marker
    with get_session_factory().begin() as session:
        session.execute(text("DELETE FROM access_logs WHERE ua = :ua"), {"ua": marker})


@pytest.fixture
def client(db_session, ua, monkeypatch):
    monkeypatch.setattr(get_settings(), "access_log_ip_key", SecretStr(KEY))
    profile = ProviderProfile(subject="s-sub", email=EMAIL, name="낯선")
    app.dependency_overrides.update({
        get_session: lambda: db_session,
        get_providers: lambda: {Provider.GOOGLE: FakeOAuth("google", {"g": profile})},
        get_token_verifiers: lambda: {Provider.GOOGLE: FakeAppTokenVerifier({"gid": profile})},
        get_frontend_url: lambda: "https://front.test",
    })
    yield TestClient(app, base_url="https://testserver", follow_redirects=False, headers={"User-Agent": ua})
    app.dependency_overrides.clear()


def events(ua: str) -> list[tuple[str, str | None, dict | None]]:
    """경로순(callback이 login 앞). at은 벽시계라 WSL에서 30초마다 뒤로 점프해 요청 순서를 보장하지 않는다."""
    with get_session_factory().begin() as session:
        result = session.execute(text("SELECT path, event, detail FROM access_logs WHERE ua = :ua ORDER BY path"),
                                 {"ua": ua})
        return [tuple(r) for r in result]


def callback(client: TestClient, code: str, state: str | None = None):
    res = client.get(f"{AUTH}/google/login")
    real = parse_qs(urlparse(res.headers["location"]).query)["state"][0]
    return client.get(f"{AUTH}/google/callback", params={"code": code, "state": state or real})


def test_web_login_outside_allowlist_is_login_denied_with_hashed_email(client, ua, monkeypatch):
    monkeypatch.setattr(get_settings(), "allowed_emails", "other@example.com")
    assert callback(client, "g").status_code == 302
    (path, event, detail), _ = events(ua)
    assert (path, event) == (f"{AUTH}/google/callback", "login_denied")
    assert detail == email_detail(EMAIL, KEY) and detail["email_masked"] == "St***@Example.com"
    assert EMAIL.lower() not in str(detail).lower()


def test_token_login_outside_allowlist_is_login_denied(client, ua, monkeypatch):
    monkeypatch.setattr(get_settings(), "allowed_emails", "other@example.com")
    assert client.post(f"{AUTH}/google/token", json={"token": "gid"}).status_code == 403
    assert events(ua) == [(f"{AUTH}/google/token", "login_denied", email_detail(EMAIL, KEY))]


def test_state_mismatch_is_oauth_expired(client, ua):
    callback(client, "g", state="other")
    assert [e[1] for e in events(ua)] == ["oauth_expired", None]


def test_bad_code_is_oauth_failed(client, ua):
    callback(client, "bad")
    assert [e[1] for e in events(ua)] == ["oauth_failed", None]


def test_invalid_app_token_is_token_invalid(client, ua):
    assert client.post(f"{AUTH}/google/token", json={"token": "forged"}).status_code == 401
    assert events(ua) == [(f"{AUTH}/google/token", "token_invalid", None)]


def test_successful_login_has_no_event(client, ua):
    assert client.post(f"{AUTH}/google/token", json={"token": "gid"}).status_code == 200
    assert [e[1] for e in events(ua)] == [None]
