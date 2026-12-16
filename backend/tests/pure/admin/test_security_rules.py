"""rules_synthetic(docs/design/admin-dashboard.md 5장·6.5). 합성 로그로 R1~R6를 시험한다.

규칙마다 "문턱 바로 아래 → 안 걸림, 문턱 → 걸림, 창 밖 → 안 걸림" 세 경우를 본다.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from apps.admin.domain.value_objects.security_rules import RULES, AccessEvent, Level, detect

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)
SINCE = NOW - timedelta(hours=24)
IP = "a" * 32
OTHER = "b" * 32
PREFIX = "203.0.113.0/24"


def ev(minutes: float, *, path: str = "/api/v1/projects", route: str | None = "/api/v1/projects", status: int = 200,
       ip: str | None = IP, prefix: str | None = PREFIX, ua: str | None = "Mozilla/5.0", event: str | None = None,
       email_hash: str | None = None, country: str | None = "KR") -> AccessEvent:
    """NOW - minutes 시각의 한 줄."""
    return AccessEvent(at=NOW - timedelta(minutes=minutes), path=path, route=route, status=status, ip_hash=ip,
                       ip_prefix=prefix, country=country, ua=ua, event=event, email_hash=email_hash)


def spread(n: int, span_minutes: float, **kw) -> list[AccessEvent]:
    """n건을 span_minutes 동안 고르게(첫 줄과 마지막 줄 사이가 span)."""
    step = span_minutes / (n - 1) if n > 1 else 0
    return [ev(30 + span_minutes - i * step, **kw) for i in range(n)]


def found(events: list[AccessEvent], rule: str) -> list:
    return [f for f in detect(events, SINCE) if f.rule == rule]


def test_rule_table_lists_six_rules_with_thresholds():
    assert [r.id for r in RULES] == ["R1", "R2", "R3", "R4", "R5", "R6"]
    assert all(r.name and r.condition for r in RULES)
    r2 = next(r for r in RULES if r.id == "R2")
    assert "300" in r2.condition and "5분" in r2.condition  # 문턱값이 화면 문장에 그대로 보인다


# --- R1 허용 목록 밖 로그인 반복 ---

def denied(n: int, span: float, **kw) -> list[AccessEvent]:
    return spread(n, span, path="/api/v1/auth/callback", status=302, event="login_denied", **kw)


def test_r1_denied_threshold():
    assert found(denied(4, 9), "R1") == []
    [f] = found(denied(5, 9), "R1")
    assert f.level == Level.WARNING and f.count == 5 and f.ip_hash == IP
    assert found(denied(5, 12), "R1") == []  # 10분 창 밖으로 퍼짐


def test_r1_distinct_emails_threshold():
    def emails(n: int, span: float) -> list[AccessEvent]:
        return [replace(e, email_hash=f"h{i}") for i, e in enumerate(denied(n, span))]
    assert found(emails(2, 50), "R1") == []
    [f] = found(emails(3, 50), "R1")
    assert f.level == Level.WARNING and f.count == 3
    assert found(emails(3, 70), "R1") == []  # 1시간 창 밖
    # 같은 이메일 반복은 다른 이메일로 세지 않는다
    assert found([replace(e, email_hash="same") for e in denied(3, 50)], "R1") == []


# --- R2 요청 급증 ---

def test_r2_burst_threshold():
    assert found(spread(299, 4), "R2") == []
    [f] = found(spread(300, 4), "R2")
    assert f.level == Level.WARNING and f.count == 300
    assert found(spread(300, 6), "R2") == []  # 5분 창 밖


def test_r2_ignores_internal_and_merges_overlapping_windows():
    internal = spread(400, 4, path="/api/v1/internal/jobs/claim", route="/api/v1/internal/jobs/claim")
    assert found(internal, "R2") == []
    [f] = found(spread(600, 8), "R2")  # 창이 겹치면 하나로
    assert f.count == 600 and f.first_at < f.last_at


# --- R3 경로 스캔 ---

def test_r3a_not_found_threshold():
    def nf(n: int, span: float) -> list[AccessEvent]:
        return spread(n, span, path="/api/v1/nope", route=None, status=404)
    assert found(nf(19, 9), "R3") == []
    [f] = found(nf(20, 9), "R3")
    assert f.level == Level.WARNING and f.count == 20 and f.sample_paths == ["/api/v1/nope"]
    assert found(nf(20, 12), "R3") == []
    # 라우트가 있는 404(없는 프로젝트 등)는 스캔이 아니다
    assert found(spread(20, 9, route="/api/v1/projects/{id}", status=404), "R3") == []


def test_r3b_probe_patterns_once_and_escalation():
    assert found([ev(10, path="/api/v1/projects/abc", route=None, status=404)], "R3") == []
    [f] = found([ev(10, path="/.env", route=None, status=404)], "R3")
    assert f.level == Level.INFO and f.count == 1
    assert found([ev(25 * 60, path="/.env", route=None, status=404)], "R3") == []  # 감지 창(24시간) 밖
    four = ["/.git/config", "/phpmyadmin/", "/cgi-bin/test", "/server-status"]  # 줄마다 패턴 하나
    [f] = found([ev(i, path=p, route=None, status=404) for i, p in enumerate(four)], "R3")
    assert f.level == Level.INFO  # 패턴 4개
    [f] = found([ev(1, path="/wp-login.php", route=None, status=404)], "R3")  # 한 경로가 /wp-·wp-login·.php 셋
    assert f.level == Level.INFO
    five = [*four, "/actuator/health"]
    [f] = found([ev(i, path=p, route=None, status=404) for i, p in enumerate(five)], "R3")
    assert f.level == Level.WARNING and f.count == 5 and len(f.sample_paths) == 3


def test_r3b_ignores_beacon_paths():
    # 비콘 줄의 path는 접속자가 보낸 화면 경로라 탐색 패턴으로 세지 않는다.
    assert found([ev(1, path="/index.php", route="/api/v1/beacon", status=204)], "R3") == []
    assert found([ev(1, path="/index.php", route=None, status=404)], "R3") != []


# --- R4 인증 실패 반복 ---

def test_r4a_unauthorized_threshold():
    def unauth(n: int, span: float, path: str = "/api/v1/projects") -> list[AccessEvent]:
        return spread(n, span, path=path, status=401)
    assert found(unauth(9, 9), "R4") == []
    [f] = found(unauth(10, 9), "R4")
    assert f.level == Level.WARNING and f.count == 10
    assert found(unauth(10, 12), "R4") == []
    assert found(unauth(30, 9, path="/api/v1/auth/me"), "R4") == []  # 로그인 확인용 401은 정상


def test_r4a_counts_login_failure_events():
    events = spread(10, 9, path="/api/v1/auth/callback", status=302, event="oauth_failed")
    [f] = found(events, "R4")
    assert f.count == 10
    mixed = spread(5, 9, status=401) + spread(5, 9, path="/api/v1/auth/token", status=401, event="token_invalid")
    assert len(found(mixed, "R4")) == 1


def test_r4b_internal_unauthorized_is_high():
    def bad_worker(n: int, span: float) -> list[AccessEvent]:
        return spread(n, span, path="/api/v1/internal/jobs/claim", route="/api/v1/internal/jobs/claim", status=401)
    assert found(bad_worker(2, 9), "R4") == []
    [f] = found(bad_worker(3, 9), "R4")
    assert f.level == Level.HIGH and f.count == 3
    assert found(bad_worker(3, 12), "R4") == []


# --- R5 관리자 API 접근 시도 ---

def test_r5_admin_denied_once():
    assert found([ev(5, path="/api/v1/admin/users", route="/api/v1/admin/users", status=200)], "R5") == []
    [f] = found([ev(5, path="/api/v1/admin/users", route="/api/v1/admin/users", status=403)], "R5")
    assert f.level == Level.HIGH and f.count == 1
    [f] = found([ev(5, path="/api/v1/admin/me", status=401), ev(3, path="/api/v1/admin", status=401)], "R5")
    assert f.count == 2
    assert found([ev(25 * 60, path="/api/v1/admin/me", status=403)], "R5") == []  # 감지 창 밖
    assert found([ev(5, path="/api/v1/administrator", status=403)], "R5") == []


# --- R6 비정상 User-Agent ---

def test_r6_tool_ua_threshold():
    assert found(spread(9, 50, ua="curl/8.5.0"), "R6") == []
    [f] = found(spread(10, 50, ua="curl/8.5.0"), "R6")
    assert f.level == Level.INFO and f.count == 10 and f.ua == "curl/8.5.0"
    assert found(spread(10, 70, ua="curl/8.5.0"), "R6") == []  # 1시간 창 밖
    [f] = found(spread(10, 50, ua=None), "R6")  # UA 없음
    assert f.level == Level.INFO
    assert found(spread(10, 50, ua="Mozilla/5.0 (iPhone)"), "R6") == []


def test_r6_attack_tool_once_is_warning():
    [f] = found([ev(5, ua="sqlmap/1.7#stable")], "R6")
    assert f.level == Level.WARNING and f.count == 1
    assert found([ev(25 * 60, ua="Nikto/2.5")], "R6") == []  # 감지 창 밖
    # 같은 키의 다른 수상한 UA와 함께면 경고 하나로 묶인다
    [f] = found([ev(5, ua="Nuclei - Open-source project"), *spread(3, 10, ua="curl/8")], "R6")
    assert f.level == Level.WARNING and f.count == 4


def test_r6_ignores_internal():
    assert found(spread(10, 50, ua="python-requests/2.31", path="/api/v1/internal/jobs/claim", status=401), "R6") == []


# --- 묶기·키·정렬 ---

def test_key_falls_back_to_prefix_and_rows_without_key_are_skipped():
    [f] = found([ev(5, ip=None, path="/api/v1/admin/me", status=403)], "R5")
    assert f.ip_hash is None and f.ip_prefix == PREFIX
    assert found([ev(5, ip=None, prefix=None, path="/api/v1/admin/me", status=403)], "R5") == []


def test_separate_keys_and_separate_windows_stay_apart():
    events = denied(5, 5) + denied(5, 5, ip=OTHER)
    assert {f.ip_hash for f in found(events, "R1")} == {IP, OTHER}
    later = [replace(e, at=e.at - timedelta(hours=3)) for e in denied(5, 5)]
    assert len(found(denied(5, 5) + later, "R1")) == 2  # 겹치지 않는 창은 따로


def test_findings_sorted_by_level_then_latest():
    events = [ev(60, ua="sqlmap"), ev(30, path="/.env", route=None, status=404),
              ev(50, path="/api/v1/admin/me", status=403), ev(10, path="/api/v1/admin/me", status=403, ip=OTHER)]
    out = detect(events, SINCE)
    assert [(f.rule, f.level) for f in out] == [
        ("R5", Level.HIGH), ("R5", Level.HIGH), ("R6", Level.WARNING), ("R3", Level.INFO)]
    assert out[0].ip_hash == OTHER  # 같은 등급은 마지막 시각 내림차순
