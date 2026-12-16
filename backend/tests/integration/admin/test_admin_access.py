"""관리자 판정 통과 조건(docs/design/admin-dashboard.md 6.5).

admin_forbidden_all: 앱에 등록된 /api/v1/admin 경로를 모두 모아(하드코딩 목록 아님) 로그인 안 함 401,
관리자 아님 403 admin_only, 관리자는 판정을 통과하는지 본다. 경로가 늘어도 이 테스트가 그대로 검사한다.
admin_empty_closed: ADMIN_EMAILS가 비면 누구도 관리자가 아니다.
admin_denied_audited: 403마다 admin_audit_logs에 denied 한 줄(요청 트랜잭션이 롤백돼도 남는다).
"""

import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session, get_session_factory
from core.matrix.grid_zion_session_manager import create_session
from main import app

ADMIN = "/api/v1/admin"
ADMIN_EMAIL = "admin@example.com"


def admin_routes() -> list[tuple[str, str]]:
    """앱에 등록된 관리자 경로(메서드, 경로). 포함된 라우터까지 펼쳐 모으고, 경로 변수는 임의 UUID로 채운다."""
    return [
        (method, re.sub(r"\{[^}]+\}", str(uuid4()), route.path))
        for route in iter_route_contexts(app.routes)
        if route.path and (route.path == ADMIN or route.path.startswith(ADMIN + "/"))
        for method in sorted(route.methods or ())
    ]


@pytest.fixture
def users(db_session):
    """관리자(대소문자 섞인 이메일), 일반 회원, 이메일 없는 계정."""
    now = datetime.now(UTC)
    ids = {"admin": uuid4(), "member": uuid4(), "no_email": uuid4()}
    emails = {"admin": " Admin@Example.com", "member": "member@example.com", "no_email": None}
    for key, user_id in ids.items():
        db_session.add(UserOrm(id=user_id, provider="google", provider_subject=f"sub-{user_id}", email=emails[key],
                               name=None, nickname=None, created_at=now, last_login_at=now))
    db_session.flush()
    yield ids
    with get_session_factory().begin() as session:  # 감사 로그는 따로 commit되므로 직접 지운다
        session.execute(text("DELETE FROM admin_audit_logs WHERE actor_user_id = ANY(:ids)"), {"ids": list(ids.values())})


@pytest.fixture
def client(db_session, users):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def auth(db_session, users):
    """사용자 이름 → Bearer 헤더."""
    def header(key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_session(db_session, users[key], datetime.now(UTC))}"}
    return header


@pytest.fixture
def admins(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_emails", ADMIN_EMAIL)


def audit_rows(user_id: UUID) -> list[tuple[str, str, int]]:
    with get_session_factory().begin() as session:
        rows = session.execute(
            text("SELECT action, path, status FROM admin_audit_logs WHERE actor_user_id = :id ORDER BY at"),
            {"id": user_id},
        )
        return [tuple(r) for r in rows]


def test_admin_forbidden_all(client, auth, admins):
    routes = admin_routes()
    assert routes, "등록된 관리자 경로가 없다"
    for method, path in routes:
        res = client.request(method, path)
        assert res.status_code == 401, (method, path)
        for key in ("member", "no_email"):
            res = client.request(method, path, headers=auth(key))
            assert (res.status_code, res.json()["error"]) == (403, "admin_only"), (key, method, path)
        # 관리자는 판정을 통과한다. 경로 변수를 임의 값으로 채워 404 등은 나올 수 있다
        res = client.request(method, path, headers=auth("admin"))
        assert res.status_code not in (401, 403) and res.status_code < 500, (method, path, res.text)


def test_admin_empty_closed(client, auth):
    assert get_settings().admin_email_set == frozenset()
    for method, path in admin_routes():
        res = client.request(method, path, headers=auth("admin"))
        assert (res.status_code, res.json()["error"]) == (403, "admin_only"), (method, path)


def test_admin_me(client, auth, admins, users):
    res = client.get(f"{ADMIN}/me", headers=auth("admin"))
    assert res.status_code == 200
    assert res.json() == {"id": str(users["admin"]), "nickname": None}


def test_admin_denied_audited(client, auth, admins, users):
    assert client.get(f"{ADMIN}/me", headers=auth("member")).status_code == 403
    assert client.get(f"{ADMIN}/me", headers=auth("admin")).status_code == 200
    assert audit_rows(users["member"]) == [("denied", f"{ADMIN}/me", 403)]
    assert audit_rows(users["admin"]) == [("view", f"{ADMIN}/me", 200)]


def test_admin_outside_allowlist_is_access_restricted(client, auth, admins, monkeypatch, users):
    """허용 목록이 먼저다. 관리자도 허용 목록 밖이면 access_restricted(판정 전이라 감사 로그 없음)."""
    monkeypatch.setattr(get_settings(), "allowed_emails", "member@example.com")
    res = client.get(f"{ADMIN}/me", headers=auth("admin"))
    assert (res.status_code, res.json()["error"]) == (403, "access_restricted")
    assert audit_rows(users["admin"]) == []


def test_audit_failure_blocks_response(client, auth, admins, monkeypatch):
    """감사 기록이 실패하면 관리자 응답도 나가지 않는다(기록 없는 조회가 없다)."""
    from apps.admin.adapter.inbound.api.v1 import admin_audit_middleware

    def broken(call):
        raise RuntimeError("DB 오류")

    monkeypatch.setattr(admin_audit_middleware, "record_admin_call", broken)
    res = client.get(f"{ADMIN}/me", headers=auth("admin"))
    assert res.status_code == 500 and "nickname" not in res.text


def test_audit_log_has_same_ip_hash_as_access_log(client, auth, admins, users, monkeypatch):
    """감사 로그 ip_hash는 방문 로그와 같은 HMAC(CF-Connecting-IP 우선)이다(1.4)."""
    from pydantic import SecretStr

    from core.matrix.grid_operator_access_log_manager import ip_hash

    monkeypatch.setattr(get_settings(), "access_log_ip_key", SecretStr("audit-key"))
    headers = {**auth("member"), "CF-Connecting-IP": "203.0.113.5"}
    assert client.get(f"{ADMIN}/me", headers=headers).status_code == 403
    with get_session_factory().begin() as session:
        stored = session.scalar(text("SELECT ip_hash FROM admin_audit_logs WHERE actor_user_id = :id"),
                                {"id": users["member"]})
    assert stored == ip_hash("203.0.113.5", "audit-key")
