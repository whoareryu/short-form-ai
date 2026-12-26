"""방문·감지 API(docs/design/admin-dashboard.md 4장·5장·6.3). access_logs를 실제 마이그레이션 뒤 스키마로 읽는다.

다른 테스트가 따로 commit한 방문 로그가 남아 있을 수 있어, 줄은 db_session에 넣고(끝나면 되돌림)
고유한 경로·ip_hash로 자기 줄만 확인한다.
"""

import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.routing import iter_route_contexts

from apps.admin.adapter.outbound.readers.sql_access_log_reader import SqlAccessLogReader
from apps.admin.domain.value_objects.report_range import SERVICE_TZ
from core.matrix.grid_operator_access_log_manager import AccessLogOrm
from main import app
from tests.integration.admin.test_admin_access import ADMIN, admins, auth, client, users  # noqa: F401  fixture

NOW = datetime.now(UTC)


def add_log(db, *, at: datetime = NOW, path: str = "/", source: str = "api", status: int = 200,
            route: str | None = "/x", ip_hash: str | None = None, ip_prefix: str | None = "203.0.113.0/24",
            country: str | None = "KR", ua: str | None = "Mozilla/5.0", referrer_host: str | None = None,
            event: str | None = None, method: str = "GET") -> None:
    db.add(AccessLogOrm(id=uuid4(), at=at, method=method, path=path, route=route, status=status, duration_ms=3,
                        ip_hash=ip_hash, ip_prefix=ip_prefix, country=country, ua=ua, user_id=None, event=event,
                        detail=None, referrer_host=referrer_host, source=source))


def new_hash() -> str:
    return secrets.token_hex(16)


def test_new_paths_are_covered_by_admin_forbidden_all():
    """admin_forbidden_all은 등록된 경로를 모두 모은다. 새 경로 셋이 그 목록에 들어 있는지 본다."""
    paths = {route.path for route in iter_route_contexts(app.routes) if route.path.startswith(ADMIN + "/")}
    assert {f"{ADMIN}/visits", f"{ADMIN}/security", f"{ADMIN}/security/ip/{{ip_hash}}"} <= paths


# --- /visits ---

def test_visits_shape_and_counts(client, auth, admins, db_session):
    page = f"/visit-test-{uuid4().hex[:8]}"
    host = f"{uuid4().hex[:8]}.example.com"
    for _ in range(3):
        add_log(db_session, path=page, source="beacon", referrer_host=host, country=None)
    add_log(db_session, path=page, source="beacon", referrer_host=None, country="JP")
    add_log(db_session, path=page, source="beacon", at=NOW - timedelta(days=40))  # 30일 밖
    db_session.flush()

    res = client.get(f"{ADMIN}/visits", params={"range": "7d"}, headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"range", "since", "days", "top_paths", "top_referrers", "countries"}
    assert body["range"] == "7d" and len(body["days"]) == 7
    assert set(body["days"][0]) == {"day", "visits", "api_requests"}
    today = NOW.astimezone(SERVICE_TZ).date().isoformat()
    assert body["days"][-1]["day"] == today and body["days"][-1]["visits"] >= 4
    assert {"path": page, "count": 4} in body["top_paths"] and len(body["top_paths"]) <= 20
    assert {"host": host, "count": 3} in body["top_referrers"] and len(body["top_referrers"]) <= 10
    assert all(r["host"] for r in body["top_referrers"])
    countries = {c["country"]: c["count"] for c in body["countries"]}
    assert countries["??"] >= 3 and countries["JP"] >= 1
    since = datetime.fromisoformat(body["since"])
    assert since.astimezone(SERVICE_TZ).time().isoformat() == "00:00:00"  # 한국 자정부터


def test_visits_counts_api_requests_separately(client, auth, admins, db_session):
    before = client.get(f"{ADMIN}/visits", params={"range": "today"}, headers=auth("admin")).json()["days"][-1]
    for _ in range(5):
        add_log(db_session, path="/api/v1/projects", source="api")
    db_session.flush()
    after = client.get(f"{ADMIN}/visits", params={"range": "today"}, headers=auth("admin")).json()
    assert len(after["days"]) == 1
    assert after["days"][-1]["visits"] == before["visits"]
    assert after["days"][-1]["api_requests"] >= before["api_requests"] + 5


def test_visits_default_and_bad_range(client, auth, admins):
    assert client.get(f"{ADMIN}/visits", headers=auth("admin")).json()["range"] == "7d"
    assert client.get(f"{ADMIN}/visits", params={"range": "1y"}, headers=auth("admin")).status_code == 422


# --- /security ---

def test_security_shape_and_findings(client, auth, admins, db_session):
    ip = new_hash()
    add_log(db_session, ip_hash=ip, path="/api/v1/admin/users", status=403, at=NOW - timedelta(minutes=10),
            ua="sqlmap/1.7")
    add_log(db_session, ip_hash=ip, path="/.env", route=None, status=404, at=NOW - timedelta(minutes=5))
    prefix_only = f"198.51.{secrets.randbelow(250)}.0/24"
    add_log(db_session, ip_hash=None, ip_prefix=prefix_only, path="/api/v1/admin/me", status=401)
    old = new_hash()
    add_log(db_session, ip_hash=old, path="/api/v1/admin/me", status=403, at=NOW - timedelta(hours=30))
    db_session.flush()

    res = client.get(f"{ADMIN}/security", headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"hours", "since", "counts", "rules", "findings", "truncated"}
    assert body["truncated"] is False and body["hours"] == 24 and set(body["counts"]) == {"high", "warning", "info"}
    assert [r["id"] for r in body["rules"]] == ["R1", "R2", "R3", "R4", "R5", "R6"]
    assert set(body["rules"][0]) == {"id", "name", "level", "condition"}

    mine = {f["rule"]: f for f in body["findings"] if f["ip_hash"] == ip}
    assert set(mine) == {"R3", "R5", "R6"}
    r5 = mine["R5"]
    assert set(r5) == {"rule", "level", "ip_hash", "ip_prefix", "country", "first_at", "last_at", "count",
                       "sample_paths", "ua"}
    assert r5["level"] == "high" and r5["count"] == 1 and r5["sample_paths"] == ["/api/v1/admin/users"]
    assert r5["ip_prefix"] == "203.0.113.0/24" and r5["country"] == "KR" and r5["ua"] == "sqlmap/1.7"
    assert mine["R3"]["level"] == "info" and mine["R6"]["level"] == "warning"

    [by_prefix] = [f for f in body["findings"] if f["ip_prefix"] == prefix_only]
    assert by_prefix["ip_hash"] is None and by_prefix["rule"] == "R5"
    assert not [f for f in body["findings"] if f["ip_hash"] == old]  # 24시간 밖

    order = {"high": 0, "warning": 1, "info": 2}
    levels = [order[f["level"]] for f in body["findings"]]
    assert levels == sorted(levels)
    assert body["counts"]["high"] == sum(f["level"] == "high" for f in body["findings"])

    wider = client.get(f"{ADMIN}/security", params={"hours": 48}, headers=auth("admin")).json()
    assert wider["hours"] == 48 and [f for f in wider["findings"] if f["ip_hash"] == old]


@pytest.mark.parametrize("hours", ["0", "169", "-1", "abc"])
def test_security_rejects_hours_out_of_range(client, auth, admins, hours):
    assert client.get(f"{ADMIN}/security", params={"hours": hours}, headers=auth("admin")).status_code == 422


def test_security_accepts_hours_bounds(client, auth, admins):
    for hours in (1, 168):
        assert client.get(f"{ADMIN}/security", params={"hours": hours}, headers=auth("admin")).status_code == 200


def test_events_since_reads_latest_limit_rows_in_time_order(db_session):
    """상한이 있으면 최근 limit줄을 시각순으로. 다른 테스트 줄과 섞이지 않게 미래 시각을 쓴다."""
    since = NOW + timedelta(days=365)
    ip = new_hash()
    for minutes in (1, 2, 3):
        add_log(db_session, ip_hash=ip, path=f"/limit-{minutes}", at=since + timedelta(minutes=minutes))
    db_session.flush()
    reader = SqlAccessLogReader(db_session)
    assert [e.path for e in reader.events_since(since, 2)] == ["/limit-2", "/limit-3"]
    assert [e.path for e in reader.events_since(since, 5)] == ["/limit-1", "/limit-2", "/limit-3"]


# --- /security/ip/{ip_hash} ---

def test_ip_requests_latest_100(client, auth, admins, db_session):
    ip = new_hash()
    for i in range(105):
        add_log(db_session, ip_hash=ip, path=f"/p/{i}", at=NOW - timedelta(minutes=i), event=None, source="api")
    add_log(db_session, ip_hash=new_hash(), path="/other")
    db_session.flush()

    res = client.get(f"{ADMIN}/security/ip/{ip}", headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ip_hash"] == ip and len(body["rows"]) == 100
    assert set(body["rows"][0]) == {"at", "method", "path", "status", "event", "ua", "country", "source"}
    assert [r["path"] for r in body["rows"][:2]] == ["/p/0", "/p/1"]  # 최근 것부터
    assert all(r["path"] != "/other" for r in body["rows"])


def test_ip_requests_finds_logged_request_by_ip_subkey_hash(client, auth, admins, monkeypatch):
    """방문 로그 미들웨어가 남긴 ip_hash(IP 용도 하위 키)로 관리자 IP 조회가 그 요청을 찾는다."""
    import hashlib
    import hmac

    from pydantic import SecretStr
    from sqlalchemy import text

    from core.matrix.grid_keymaker_secret_manager import get_settings
    from core.matrix.grid_oracle_database_manager import get_session_factory

    monkeypatch.setattr(get_settings(), "access_log_ip_key", SecretStr("lookup-key"))
    ip, ua = "203.0.113.88", f"ip-lookup-test/{uuid4()}"
    subkey = hmac.new(b"lookup-key", b"cutpick/ip-hash/v2", hashlib.sha256).digest()
    expected = hmac.new(subkey, ip.encode(), hashlib.sha256).hexdigest()[:32]
    try:
        client.get("/wp-login.php", headers={"CF-Connecting-IP": ip, "User-Agent": ua})
        res = client.get(f"{ADMIN}/security/ip/{expected}", headers=auth("admin"))
        assert res.status_code == 200, res.text
        assert [r["path"] for r in res.json()["rows"] if r["ua"] == ua] == ["/wp-login.php"]
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM access_logs WHERE ua = :ua"), {"ua": ua})


@pytest.mark.parametrize("bad", ["abc", "A" * 32, "g" * 32, "a" * 31, "a" * 33])
def test_ip_requests_rejects_bad_hash(client, auth, admins, bad):
    assert client.get(f"{ADMIN}/security/ip/{bad}", headers=auth("admin")).status_code == 422
