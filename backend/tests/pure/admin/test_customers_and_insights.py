"""고객 정보·인사이트 도메인과 유스케이스 테스트. 대역은 output port만."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from apps.admin.app.dtos.admin_dtos import AdminCall
from apps.admin.app.dtos.customer_dtos import CustomerProject, CustomerRecord, CustomerStats, RevealEmail
from apps.admin.app.dtos.insight_dtos import DailyCount, ProjectTotals, ServiceMetrics, WeeklyReport
from apps.admin.app.ports.output.customer_reader import CustomerReader
from apps.admin.app.ports.output.service_metrics_reader import ServiceMetricsReader
from apps.admin.app.ports.output.weekly_report_reader import WeeklyReportReader
from apps.admin.app.use_cases import customer_use_cases
from apps.admin.app.use_cases.admin_use_cases import RecordAdminCallService
from apps.admin.app.use_cases.customer_use_cases import (
    GetCustomerService,
    ListCustomersService,
    RevealCustomerEmailService,
)
from apps.admin.app.use_cases.insight_use_cases import GetServiceInsightsService, GetWeeklyReportsService
from apps.admin.domain.errors import CustomerNotFound, InvalidCursor
from apps.admin.domain.value_objects.audit_action import AuditAction
from apps.admin.domain.value_objects.customer_cursor import CustomerCursor
from apps.admin.domain.value_objects.report_range import SERVICE_TZ, ReportRange
from apps.admin.domain.value_objects.masked_email import mask_email
from tests.pure.admin.test_admin_use_cases import FakeAuditLog, FixedClock

NOW = datetime(2026, 12, 16, tzinfo=UTC)  # 한국 시간 12월 16일 09시


@pytest.mark.parametrize(("email", "masked"), [
    ("abcd@gmail.com", "ab***@gmail.com"),
    ("abc@x.kr", "ab***@x.kr"),
    ("ab@x.kr", "a***@x.kr"),
    ("a@x.kr", "a***@x.kr"),
    (" Kim.Lee@Example.com ", "Ki***@Example.com"),
    ("no-at-sign", "***"),
    ("", None),
    (None, None),
])
def test_mask_email(email, masked):
    assert mask_email(email) == masked


def test_cursor_round_trip_and_rejects_garbage():
    cursor = CustomerCursor(NOW, uuid4())
    assert CustomerCursor.parse(cursor.encode()) == cursor
    for bad in ("", "x|y", f"{NOW.isoformat()}", f"2026-12-16T00:00:00|{uuid4()}", f"{NOW.isoformat()}|nope"):
        with pytest.raises(InvalidCursor):
            CustomerCursor.parse(bad)


def test_range_uses_korean_days():
    late = datetime(2026, 12, 16, 15, 30, tzinfo=UTC)  # 한국은 이미 17일 00:30
    assert ReportRange("today").days_list(late) == [date(2026, 12, 17)]
    assert ReportRange("today").since(late) == datetime(2026, 12, 17, tzinfo=SERVICE_TZ)
    assert ReportRange("7d").days_list(NOW) == [date(2026, 12, 10) + timedelta(days=i) for i in range(7)]
    assert len(ReportRange("30d").days_list(NOW)) == 30 and ReportRange("30d").days_list(NOW)[-1] == date(2026, 12, 16)


def record(user_id: UUID, active: datetime, email: str | None = "person@example.com") -> CustomerRecord:
    stats = CustomerStats(projects=1, video_projects=1, photo_projects=0, done=1, failed=0, shorts=3,
                          uploaded_bytes=10, live_sessions=1)
    return CustomerRecord(id=user_id, nickname=None, email=email, provider="google", created_at=NOW,
                          last_login_at=NOW, last_active_at=active, stats=stats)


class FakeCustomerReader(CustomerReader):
    def __init__(self, records: list[CustomerRecord]) -> None:
        self.records = records
        self.calls: list[tuple[CustomerCursor | None, int]] = []

    def page(self, after, limit, now):
        self.calls.append((after, limit))
        return self.records[:limit]

    def get(self, user_id, now):
        return next((r for r in self.records if r.id == user_id), None)

    def projects(self, user_id):
        return [CustomerProject(id=uuid4(), kind="video", status="done", failed_stage=None, created_at=NOW)]


def test_list_masks_email_and_pages(monkeypatch):
    monkeypatch.setattr(customer_use_cases, "PAGE_SIZE", 2)
    records = [record(uuid4(), NOW - timedelta(hours=i)) for i in range(3)]
    reader = FakeCustomerReader(records)
    page = ListCustomersService(reader, FixedClock()).execute(None)
    assert reader.calls == [(None, 3)]  # 다음 쪽이 있는지 보려고 하나 더 읽는다
    assert [c.id for c in page.items] == [r.id for r in records[:2]]
    assert page.next_cursor == CustomerCursor(records[1].last_active_at, records[1].id).encode()
    assert "person@example.com" not in page.model_dump_json()
    assert page.items[0].email_masked == "pe***@example.com"

    last = ListCustomersService(FakeCustomerReader(records[:2]), FixedClock()).execute(page.next_cursor)
    assert last.next_cursor is None


def test_list_rejects_bad_cursor():
    with pytest.raises(InvalidCursor):
        ListCustomersService(FakeCustomerReader([]), FixedClock()).execute("nope")


def test_detail_and_reveal():
    user = uuid4()
    reader = FakeCustomerReader([record(user, NOW)])
    detail = GetCustomerService(reader, FixedClock()).execute(user)
    assert detail.customer.email_masked == "pe***@example.com" and len(detail.projects) == 1
    assert RevealCustomerEmailService(reader, FixedClock()).execute(RevealEmail(user_id=user)).email == "person@example.com"
    with pytest.raises(CustomerNotFound):
        GetCustomerService(reader, FixedClock()).execute(uuid4())
    with pytest.raises(CustomerNotFound):
        RevealCustomerEmailService(reader, FixedClock()).execute(RevealEmail(user_id=uuid4()))


def test_reveal_is_audited_with_target_and_reason():
    log, actor, target = FakeAuditLog(), uuid4(), uuid4()
    service = RecordAdminCallService(log, FixedClock())
    path = f"/api/v1/admin/users/{target}/email"
    service.execute(AdminCall(actor_user_id=actor, denied=False, path=path, status=200,
                              reveal_target=target, reason="문의 회신"))
    service.execute(AdminCall(actor_user_id=actor, denied=True, path=path, status=403, reveal_target=target))
    assert [(e.action, e.target, e.reason) for e in log.entries] == [
        (AuditAction.REVEAL_EMAIL, f"user:{target}", "문의 회신"),
        (AuditAction.DENIED, None, None),  # 거절은 거절로만 남긴다
    ]


class FakeMetrics(ServiceMetricsReader):
    def __init__(self, metrics: ServiceMetrics) -> None:
        self.metrics = metrics
        self.since: datetime | None = None

    def read(self, since, now):
        self.since = since
        return self.metrics


def metrics(done: int, failed: int, daily: list[DailyCount]) -> ServiceMetrics:
    totals = ProjectTotals(projects=done + failed, video_projects=done + failed, photo_projects=0,
                           done=done, failed=failed, uploaded_bytes=0)
    return ServiceMetrics(signups=1, active_users_7d=1, totals=totals, daily=daily, failures=[], retries=[], jobs=[])


def test_insights_fill_empty_days_and_rate():
    reader = FakeMetrics(metrics(3, 1, [DailyCount(day=date(2026, 12, 12), signups=2)]))
    result = GetServiceInsightsService(reader, FixedClock()).execute("7d")
    assert reader.since == datetime(2026, 12, 10, tzinfo=SERVICE_TZ) == result.since
    assert [d.day for d in result.daily] == ReportRange("7d").days_list(NOW)
    assert [d.signups for d in result.daily] == [0, 0, 2, 0, 0, 0, 0]
    assert result.completion_rate == 0.75
    empty = GetServiceInsightsService(FakeMetrics(metrics(0, 0, [])), FixedClock()).execute("today")
    assert empty.completion_rate is None and len(empty.daily) == 1


class FakeWeekly(WeeklyReportReader):
    def __init__(self, reports):
        self.reports = reports

    def latest(self, limit):
        return self.reports


def test_weekly_reports_connected_or_not():
    report = WeeklyReport(week="2026-W50", start="2026-12-07", end="2026-12-13", posts=3, linked=2,
                          baseline_views=100.0, suggest={"format": None})
    assert GetWeeklyReportsService(FakeWeekly(None)).execute().model_dump() == {"connected": False, "reports": []}
    connected = GetWeeklyReportsService(FakeWeekly([report])).execute()
    assert connected.connected and connected.reports == [report]

