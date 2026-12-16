"""방문·감지 유스케이스 구현. 감지는 열 때마다 원본 줄로 계산한다(알림 테이블 없음)."""

from collections import Counter
from datetime import timedelta

from apps.admin.app.dtos.visit_dtos import (
    IpRequests,
    LevelCounts,
    RuleInfo,
    SecurityFinding,
    SecurityReport,
    VisitDay,
    VisitRangeKey,
    Visits,
)
from apps.admin.app.ports.input.visit_use_cases import GetIpRequests, GetSecurityReport, GetVisits
from apps.admin.app.ports.output.access_log_reader import AccessLogReader
from apps.admin.app.ports.output.clock import Clock
from apps.admin.domain.value_objects.report_range import ReportRange
from apps.admin.domain.value_objects.security_rules import RULES, detect

TOP_PATHS = 20
TOP_REFERRERS = 10
IP_REQUESTS = 100
MAX_SECURITY_EVENTS = 200_000  # 감지가 한 번에 읽는 줄 상한. 넘으면 최근 쪽만 판정하고 truncated를 켠다


class GetVisitsService(GetVisits):
    def __init__(self, reader: AccessLogReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    def execute(self, range_key: VisitRangeKey) -> Visits:
        now = self._clock.now()
        period = ReportRange(range_key)
        since = period.since(now)
        counts = self._reader.visit_counts(since, TOP_PATHS, TOP_REFERRERS)
        by_day = {d.day: d for d in counts.days}
        days = [by_day.get(day, VisitDay(day=day)) for day in period.days_list(now)]  # 빈 날은 0
        return Visits(**counts.model_dump(exclude={"days"}), days=days, range=range_key, since=since)


class GetSecurityReportService(GetSecurityReport):
    def __init__(self, reader: AccessLogReader, clock: Clock, max_events: int = MAX_SECURITY_EVENTS) -> None:
        self._reader = reader
        self._clock = clock
        self._max_events = max_events

    def execute(self, hours: int) -> SecurityReport:
        since = self._clock.now() - timedelta(hours=hours)
        events = self._reader.events_since(since, self._max_events + 1)  # 한 줄 더 읽어 넘쳤는지 안다
        truncated = len(events) > self._max_events
        findings = detect(events[-self._max_events:] if truncated else events, since)
        levels = Counter(f.level.value for f in findings)
        return SecurityReport(
            hours=hours, since=since, counts=LevelCounts(**levels), truncated=truncated,
            rules=[RuleInfo(id=r.id, name=r.name, level=r.level.value, condition=r.condition) for r in RULES],
            findings=[SecurityFinding(**{**f.__dict__, "level": f.level.value}) for f in findings],
        )


class GetIpRequestsService(GetIpRequests):
    def __init__(self, reader: AccessLogReader) -> None:
        self._reader = reader

    def execute(self, ip_hash: str) -> IpRequests:
        return IpRequests(ip_hash=ip_hash, rows=self._reader.recent_by_ip(ip_hash, IP_REQUESTS))
