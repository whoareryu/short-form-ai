"""access_log_fields(docs/design/admin-dashboard.md 6.5)와 비콘(4.2).

요청 한 번에 한 줄, 원문 IP는 어느 열에도 없음, /health·정상 작업자 요청·CORS 사전 확인은 안 남음,
틀린 작업자 토큰은 남음, 기록이 실패해도 응답은 그대로. 기록은 요청 트랜잭션과 따로 commit되므로
각 테스트는 고유한 User-Agent로 자기 줄만 찾고 끝나면 지운다.
"""

import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from core.matrix import grid_operator_access_log_manager as access_log
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session, get_session_factory
from core.matrix.grid_zion_session_manager import create_session
from main import app

IP = "203.0.113.77"
KEY = "test-ip-key"
WORKER = "test-worker-token-for-access-log"
BEACON = "/api/v1/beacon"
COLUMNS = ("id, at, method, path, route, status, duration_ms, ip_hash, ip_prefix, country, ua, user_id, event, "
           "detail, referrer_host, source")


@pytest.fixture
def ua():
    marker = f"access-log-test/{uuid4()}"
    yield marker
    with get_session_factory().begin() as session:
        session.execute(text("DELETE FROM access_logs WHERE ua = :ua"), {"ua": marker})


@pytest.fixture
def client(db_session, ua, monkeypatch):
    monkeypatch.setattr(get_settings(), "access_log_ip_key", SecretStr(KEY))
    monkeypatch.setattr(get_settings(), "worker_token", SecretStr(WORKER))
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app, headers={"User-Agent": ua, "CF-Connecting-IP": IP, "CF-IPCountry": "KR"})
    app.dependency_overrides.clear()


def rows(ua: str) -> list[dict]:
    with get_session_factory().begin() as session:
        result = session.execute(text(f"SELECT {COLUMNS} FROM access_logs WHERE ua = :ua ORDER BY at"), {"ua": ua})
        return [dict(r._mapping) for r in result]


def test_one_row_per_request_without_raw_ip(client, ua, db_session):
    user_id = uuid4()
    token = create_session(db_session, user_id, datetime.now(UTC))
    res = client.get("/api/v1/projects?limit=5", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text
    [row] = rows(ua)
    assert row["method"] == "GET" and row["path"] == "/api/v1/projects"  # 질의 문자열 제외
    assert row["route"] == "/api/v1/projects" and row["status"] == 200 and row["source"] == "api"
    assert row["ip_hash"] == access_log.ip_hash(IP, KEY) and len(row["ip_hash"]) == 32
    assert row["ip_prefix"] == "203.0.113.0/24" and row["country"] == "KR"
    assert row["user_id"] == user_id and row["duration_ms"] >= 0 and row["event"] is None
    assert IP not in repr(row)  # 원문 IP는 어느 열에도 없다


def test_not_found_has_no_route_and_anonymous_has_no_user(client, ua):
    assert client.get("/wp-login.php").status_code == 404
    [row] = rows(ua)
    assert (row["path"], row["route"], row["status"], row["user_id"]) == ("/wp-login.php", None, 404, None)


def test_health_and_valid_worker_requests_are_not_logged(client, ua):
    client.get("/health")
    client.post("/api/v1/internal/jobs/claim", json={"worker_id": "w1", "kinds": ["preprocess"]},
                headers={"X-Worker-Token": WORKER})
    assert rows(ua) == []


def test_wrong_worker_token_is_logged(client, ua):
    res = client.post("/api/v1/internal/jobs/claim", json={"worker_id": "w1", "kinds": ["preprocess"]},
                      headers={"X-Worker-Token": "wrong"})
    assert res.status_code == 401
    [row] = rows(ua)
    assert (row["path"], row["status"]) == ("/api/v1/internal/jobs/claim", 401)


def test_write_failure_keeps_response(client, ua, monkeypatch, caplog):
    def boom(row):
        raise RuntimeError("db down")

    monkeypatch.setattr(access_log, "write_access_log", boom)
    with caplog.at_level(logging.WARNING):
        res = client.get("/api/v1/auth/me")
    assert res.status_code == 401 and res.json()["error"] == "Unauthenticated"
    assert "방문 로그" in caplog.text


def test_no_ip_hash_without_key(client, ua, monkeypatch):
    monkeypatch.setattr(get_settings(), "access_log_ip_key", SecretStr(""))
    client.get("/api/v1/auth/me")
    [row] = rows(ua)
    assert row["ip_hash"] is None and row["ip_prefix"] == "203.0.113.0/24"


# 비콘(4.2): 로그인 없이 204, 쿠키 없음, 검증, 분당 상한


def test_beacon_records_page_visit(client, ua):
    res = client.post(BEACON, json={"path": "/projects/abc", "referrer_host": "www.google.com"})
    assert res.status_code == 204 and "set-cookie" not in res.headers
    [row] = rows(ua)
    assert row["source"] == "beacon" and row["path"] == "/projects/abc" and row["referrer_host"] == "www.google.com"
    assert row["status"] == 204 and row["ip_hash"] == access_log.ip_hash(IP, KEY)


def test_beacon_referrer_is_optional(client, ua):
    assert client.post(BEACON, json={"path": "/", "referrer_host": None}).status_code == 204
    [row] = rows(ua)
    assert row["referrer_host"] is None


@pytest.mark.parametrize("body", [
    {"path": "projects"},  # /로 시작하지 않음
    {"path": "/" + "a" * 256},  # 257자
    {"referrer_host": "x"},  # path 없음
])
def test_beacon_rejects_bad_path(client, ua, body):
    assert client.post(BEACON, json=body).status_code == 422
    assert all(r["source"] == "api" for r in rows(ua))  # 검증 실패는 API 요청 한 줄로만 남는다


def test_beacon_body_over_1kb_is_413(client, ua):
    res = client.post(BEACON, content=b'{"path": "/", "referrer_host": "' + b"a" * 1100 + b'"}',
                      headers={"content-type": "application/json"})
    assert res.status_code == 413
    assert all(r["source"] == "api" for r in rows(ua))


def test_beacon_over_60_per_minute_is_dropped(client, ua):
    now = datetime.now(UTC)
    with get_session_factory().begin() as session:
        for i in range(60):
            session.execute(text(
                "INSERT INTO access_logs (id, at, method, path, status, duration_ms, ip_hash, ua, source) "
                "VALUES (:id, :at, 'POST', '/', 204, 1, :h, :ua, 'beacon')"
            ), {"id": uuid4(), "at": now - timedelta(seconds=i % 50), "h": access_log.ip_hash(IP, KEY), "ua": ua})
    res = client.post(BEACON, json={"path": "/after-limit"})
    assert res.status_code == 204  # 버려도 응답은 같다
    assert [r for r in rows(ua) if r["path"] == "/after-limit"] == []


def test_beacon_cors_preflight_allowed_and_not_logged(client, ua):
    """화면은 credentials 없이 JSON으로 보낸다. 사전 확인은 비콘마다 한 줄이 더 생기므로 남기지 않는다."""
    origin = get_settings().cors_origins[0]
    res = client.options(BEACON, headers={
        "Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type",
    })
    assert res.status_code == 200 and res.headers["access-control-allow-origin"] == origin
    assert "POST" in res.headers["access-control-allow-methods"]
    assert "content-type" in res.headers["access-control-allow-headers"].lower()
    res = client.post(BEACON, json={"path": "/"}, headers={"Origin": origin})
    assert res.status_code == 204 and res.headers["access-control-allow-origin"] == origin
    assert [r["method"] for r in rows(ua)] == ["POST"]
