"""방문·감지 유스케이스. 대역은 output port(AccessLogReader, Clock)만."""

from datetime import date, datetime, timedelta

from apps.admin.app.dtos.visit_dtos import IpRequest, PathCount, VisitCounts, VisitDay
from apps.admin.app.ports.output.access_log_reader import AccessLogReader
from apps.admin.app.use_cases.visit_use_cases import GetIpRequestsService, GetSecurityReportService, GetVisitsService
from apps.admin.domain.value_objects.security_rules import AccessEvent
from tests.pure.admin.test_admin_use_cases import NOW, FixedClock

IP = "c" * 32


class FakeAccessLogReader(AccessLogReader):
    def __init__(self, events: list[AccessEvent] | None = None) -> None:
        self.events = events or []
        self.calls: list = []

    def visit_counts(self, since: datetime, paths: int, referrers: int) -> VisitCounts:
        self.calls.append(("visits", since, paths, referrers))
        today = NOW.date()
        return VisitCounts(days=[VisitDay(day=today, visits=3, api_requests=7)],
                           top_paths=[PathCount(path="/", count=3)], top_referrers=[], countries=[])

    def events_since(self, since: datetime) -> list[AccessEvent]:
        self.calls.append(("events", since))
        return self.events

    def recent_by_ip(self, ip_hash: str, limit: int) -> list[IpRequest]:
        self.calls.append(("ip", ip_hash, limit))
        return [IpRequest(at=NOW, method="GET", path="/", status=200, event=None, ua=None, country=None,
                          source="beacon")]


def test_visits_fill_every_day_of_range():
    reader = FakeAccessLogReader()
    visits = GetVisitsService(reader, FixedClock()).execute("7d")
    assert visits.range == "7d" and len(visits.days) == 7
    assert visits.days[-1].day == date(2026, 12, 16) and visits.days[-1].visits == 3
    assert all(d.visits == 0 and d.api_requests == 0 for d in visits.days[:-1])
    assert reader.calls == [("visits", visits.since, 20, 10)]


def test_security_report_counts_levels_and_lists_rules():
    events = [AccessEvent(at=NOW - timedelta(minutes=5), path="/api/v1/admin/me", route=None, status=403,
                          ip_hash=IP, ip_prefix=None),
              AccessEvent(at=NOW - timedelta(minutes=4), path="/.env", route=None, status=404,
                          ip_hash=IP, ip_prefix=None)]
    reader = FakeAccessLogReader(events)
    report = GetSecurityReportService(reader, FixedClock()).execute(24)
    assert report.hours == 24 and report.since == NOW - timedelta(hours=24)
    assert reader.calls == [("events", report.since)]
    assert report.counts.model_dump() == {"high": 1, "warning": 0, "info": 1}
    assert [r.id for r in report.rules] == ["R1", "R2", "R3", "R4", "R5", "R6"]
    assert [(f.rule, f.level) for f in report.findings] == [("R5", "high"), ("R3", "info")]


def test_ip_requests_reads_latest_100():
    reader = FakeAccessLogReader()
    out = GetIpRequestsService(reader).execute(IP)
    assert out.ip_hash == IP and len(out.rows) == 1
    assert reader.calls == [("ip", IP, 100)]
