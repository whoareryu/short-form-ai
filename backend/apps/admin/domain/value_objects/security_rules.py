"""부적절한 접근 감지 규칙 R1~R6(docs/design/admin-dashboard.md 5장). 순수 함수, 숫자 규칙만.

문턱값은 이 파일 한곳에 두고 규칙 설명(`RULES`)에 그대로 넣어 화면에 보인다. 감지하고 보여 주기만 한다.
- 키는 `ip_hash`, 없으면 `ip_prefix`(ACCESS_LOG_IP_KEY가 없는 운영 상황). 둘 다 없는 줄은 세지 않는다.
- "N분에 M건" 규칙은 미끄러지는 창으로 세고, 같은 규칙·같은 키에서 줄을 함께 가진 창은 하나로 묶는다.
- "한 번이라도" 규칙은 감지 창(since 이후) 안의 해당 줄을 키마다 하나로 묶는다.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

INTERNAL_PREFIX = "/api/v1/internal"
ADMIN_PREFIX = "/api/v1/admin"
SAMPLE_PATHS = 3

R1_DENIED, R1_DENIED_WINDOW = 5, timedelta(minutes=10)
R1_EMAILS, R1_EMAILS_WINDOW = 3, timedelta(hours=1)
R2_REQUESTS, R2_WINDOW = 300, timedelta(minutes=5)
R3_NOT_FOUND, R3_WINDOW = 20, timedelta(minutes=10)
R3_PROBES = ("/wp-", "wp-login", "xmlrpc.php", ".env", ".git", "phpmyadmin", "/cgi-bin", "/actuator",
             "/server-status", "/.aws", "/vendor/")
R3_PROBE_SUFFIX = ".php"
R3_PROBES_WARNING = 5
BEACON_ROUTE = "/api/v1/beacon"  # 비콘 줄의 route(path는 화면 경로로 바뀐다)
R4_UNAUTHORIZED, R4_WINDOW = 10, timedelta(minutes=10)
R4_EXCLUDED_PATH = "/api/v1/auth/me"
R4_EVENTS = ("oauth_failed", "token_invalid")
R4_INTERNAL, R4_INTERNAL_WINDOW = 3, timedelta(minutes=10)
R6_TOOLS = ("sqlmap", "nikto", "nmap", "masscan", "zgrab", "nuclei", "curl", "python-requests", "go-http-client",
            "wget")
R6_ATTACK_TOOLS = ("sqlmap", "nikto", "nuclei")
R6_REQUESTS, R6_WINDOW = 10, timedelta(hours=1)


class Level(StrEnum):
    HIGH = "high"
    WARNING = "warning"
    INFO = "info"


_LEVEL_ORDER = {Level.HIGH: 0, Level.WARNING: 1, Level.INFO: 2}


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    level: Level  # 기본 등급
    condition: str  # 사람이 읽는 문턱 설명


def _m(window: timedelta) -> str:
    minutes = int(window.total_seconds() // 60)
    return f"{minutes // 60}시간" if minutes % 60 == 0 else f"{minutes}분"


RULES: tuple[Rule, ...] = (
    Rule("R1", "허용 목록 밖 로그인 반복", Level.WARNING,
         f"같은 IP의 로그인 거절 {_m(R1_DENIED_WINDOW)}에 {R1_DENIED}회 이상, "
         f"또는 같은 IP에서 서로 다른 이메일 {_m(R1_EMAILS_WINDOW)}에 {R1_EMAILS}개 이상"),
    Rule("R2", "요청 급증", Level.WARNING,
         f"같은 IP 요청 {_m(R2_WINDOW)}에 {R2_REQUESTS}건 이상(작업자 internal 제외)"),
    Rule("R3", "경로 스캔", Level.WARNING,
         f"(가) 같은 IP의 없는 경로 404 {_m(R3_WINDOW)}에 {R3_NOT_FOUND}건 이상 → 경고. "
         f"(나) 탐색 경로({', '.join(R3_PROBES)}, {R3_PROBE_SUFFIX}로 끝남) 한 번 → 정보, "
         f"서로 다른 패턴 {R3_PROBES_WARNING}개 이상 → 경고"),
    Rule("R4", "인증 실패 반복", Level.WARNING,
         f"(가) 같은 IP의 401({R4_EXCLUDED_PATH}·internal 제외)과 {'·'.join(R4_EVENTS)} "
         f"{_m(R4_WINDOW)}에 {R4_UNAUTHORIZED}건 이상 → 경고. "
         f"(나) internal 경로 401(작업자 토큰 틀림) {_m(R4_INTERNAL_WINDOW)}에 {R4_INTERNAL}건 이상 → 높음"),
    Rule("R5", "관리자 API 접근 시도", Level.HIGH, f"{ADMIN_PREFIX}/*에 401 또는 403 한 번이라도"),
    Rule("R6", "비정상 User-Agent", Level.INFO,
         f"UA가 비었거나 도구 이름({', '.join(R6_TOOLS)}) 포함, 같은 IP {_m(R6_WINDOW)}에 {R6_REQUESTS}건 이상"
         f"(internal 제외) → 정보. {'·'.join(R6_ATTACK_TOOLS)}는 한 번에 경고"),
)


@dataclass(frozen=True)
class AccessEvent:
    """감지에 필요한 access_logs 한 줄."""

    at: datetime
    path: str
    route: str | None  # 없으면 없는 경로(404 판정)
    status: int
    ip_hash: str | None
    ip_prefix: str | None
    country: str | None = None
    ua: str | None = None
    event: str | None = None
    email_hash: str | None = None  # 로그인 거절의 detail.email_hash

    @property
    def key(self) -> str | None:
        return self.ip_hash or self.ip_prefix


@dataclass(frozen=True)
class Finding:
    rule: str
    level: Level
    ip_hash: str | None
    ip_prefix: str | None
    country: str | None
    first_at: datetime
    last_at: datetime
    count: int
    sample_paths: list[str]
    ua: str | None


def _internal(e: AccessEvent) -> bool:
    return e.path.startswith(INTERNAL_PREFIX)


def _probes(path: str) -> set[str]:
    lower = path.lower()
    hits = {p for p in R3_PROBES if p in lower}
    if lower.endswith(R3_PROBE_SUFFIX):
        hits.add(R3_PROBE_SUFFIX)
    return hits


def _suspicious_ua(e: AccessEvent) -> bool:
    ua = (e.ua or "").strip().lower()
    return not ua or any(t in ua for t in R6_TOOLS)


def _attack_tool(e: AccessEvent) -> bool:
    ua = (e.ua or "").lower()
    return any(t in ua for t in R6_ATTACK_TOOLS)


def _windows(rows: list[AccessEvent], window: timedelta, threshold: int,
             value: Callable[[AccessEvent], object] | None = None) -> list[list[AccessEvent]]:
    """시각순 rows에서 window 안 건수(value가 있으면 서로 다른 값 수)가 threshold 이상인 창을 찾아,
    줄을 함께 가진 창끼리 묶은 묶음들. 창 안은 첫 줄과 마지막 줄의 차가 window보다 작은 줄들이다."""
    clusters: list[list[int]] = []
    seen: Counter = Counter()
    start = 0
    for i, row in enumerate(rows):
        if value:
            seen[value(row)] += 1
        while row.at - rows[start].at >= window:
            if value:
                old = value(rows[start])
                seen[old] -= 1
                if not seen[old]:
                    del seen[old]
            start += 1
        size = len(seen) if value else i - start + 1
        if size >= threshold:
            if clusters and start <= clusters[-1][1]:
                clusters[-1][1] = i
            else:
                clusters.append([start, i])
    return [rows[lo:hi + 1] for lo, hi in clusters]


def _finding(rule: str, level: Level, rows: list[AccessEvent]) -> Finding:
    last = rows[-1]
    paths = list(dict.fromkeys(r.path for r in reversed(rows)))[:SAMPLE_PATHS]  # 최근 경로부터
    return Finding(
        rule=rule, level=level, ip_hash=last.ip_hash, ip_prefix=last.ip_prefix,
        country=next((r.country for r in reversed(rows) if r.country), None),
        first_at=rows[0].at, last_at=last.at, count=len(rows), sample_paths=paths, ua=last.ua,
    )


def _windowed(rule: str, level: Level, rows: list[AccessEvent], window: timedelta, threshold: int,
              value: Callable[[AccessEvent], object] | None = None) -> list[Finding]:
    return [_finding(rule, level, c) for c in _windows(rows, window, threshold, value)] if rows else []


def _key_findings(rows: list[AccessEvent]) -> list[Finding]:
    """한 키의 시각순 줄에서 모든 규칙을 판정한다."""
    out: list[Finding] = []
    external = [e for e in rows if not _internal(e)]

    denied = [e for e in rows if e.event == "login_denied"]
    out += _windowed("R1", Level.WARNING, denied, R1_DENIED_WINDOW, R1_DENIED)
    out += _windowed("R1", Level.WARNING, [e for e in denied if e.email_hash], R1_EMAILS_WINDOW, R1_EMAILS,
                     value=lambda e: e.email_hash)

    out += _windowed("R2", Level.WARNING, external, R2_WINDOW, R2_REQUESTS)

    out += _windowed("R3", Level.WARNING, [e for e in rows if e.status == 404 and e.route is None],
                     R3_WINDOW, R3_NOT_FOUND)
    # 비콘 줄의 path는 접속자가 보낸 화면 경로라 탐색 패턴 판정에서 뺀다.
    probes = [e for e in rows if e.route != BEACON_ROUTE and _probes(e.path)]
    if probes:
        kinds = set().union(*(_probes(e.path) for e in probes))
        out.append(_finding("R3", Level.WARNING if len(kinds) >= R3_PROBES_WARNING else Level.INFO, probes))

    unauthorized = [e for e in external
                    if (e.status == 401 and e.path != R4_EXCLUDED_PATH) or e.event in R4_EVENTS]
    out += _windowed("R4", Level.WARNING, unauthorized, R4_WINDOW, R4_UNAUTHORIZED)
    out += _windowed("R4", Level.HIGH, [e for e in rows if _internal(e) and e.status == 401],
                     R4_INTERNAL_WINDOW, R4_INTERNAL)

    admin = [e for e in rows if e.status in (401, 403)
             and (e.path == ADMIN_PREFIX or e.path.startswith(ADMIN_PREFIX + "/"))]
    if admin:
        out.append(_finding("R5", Level.HIGH, admin))

    odd_ua = [e for e in external if _suspicious_ua(e)]
    if any(_attack_tool(e) for e in odd_ua):
        out.append(_finding("R6", Level.WARNING, odd_ua))
    else:
        out += _windowed("R6", Level.INFO, odd_ua, R6_WINDOW, R6_REQUESTS)
    return out


def detect(events: Iterable[AccessEvent], since: datetime) -> list[Finding]:
    """since 이후 줄로 R1~R6를 판정한다. 등급(높음→경고→정보) 다음 마지막 시각 내림차순."""
    by_key: dict[str, list[AccessEvent]] = defaultdict(list)
    for e in events:
        if e.at >= since and e.key:
            by_key[e.key].append(e)
    findings = [f for rows in by_key.values() for f in _key_findings(sorted(rows, key=lambda e: e.at))]
    findings.sort(key=lambda f: f.last_at, reverse=True)
    findings.sort(key=lambda f: _LEVEL_ORDER[f.level])
    return findings
