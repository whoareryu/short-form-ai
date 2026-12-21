"""admin 유스케이스 테스트. 대역은 output port만."""

from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest

from apps.admin.app.dtos.admin_dtos import AdminCall, LlmCostRow
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.llm_cost_reader import LlmCostReader
from apps.admin.app.ports.output.user_reader import UserReader
from apps.admin.app.use_cases.admin_use_cases import GetAdminMeService, GetLlmCostsService, RecordAdminCallService
from apps.admin.domain.entities.audit_entry import MAX_PATH, AuditEntry
from apps.admin.domain.value_objects.audit_action import AuditAction
from apps.admin.domain.value_objects.report_range import SERVICE_TZ, ReportRange

NOW = datetime(2026, 12, 16, tzinfo=UTC)


class FakeAuditLog(AuditLog):
    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    def add(self, entry: AuditEntry) -> None:
        self.entries.append(entry)

    def count_actor(self, user_id: UUID) -> int:
        return sum(e.actor_user_id == user_id for e in self.entries)

    def unlink_actor(self, user_id: UUID) -> int:
        hit = [e for e in self.entries if e.actor_user_id == user_id]
        self.entries = [replace(e, actor_user_id=None) if e in hit else e for e in self.entries]
        return len(hit)


class FixedClock(Clock):
    def now(self) -> datetime:
        return NOW


class FakeUserReader(UserReader):
    def __init__(self, nicknames: dict[UUID, str]) -> None:
        self.nicknames = nicknames

    def nickname(self, user_id: UUID) -> str | None:
        return self.nicknames.get(user_id)


def test_records_view_and_denied():
    log, actor = FakeAuditLog(), uuid4()
    service = RecordAdminCallService(log, FixedClock())
    service.execute(AdminCall(actor_user_id=actor, denied=False, path="/api/v1/admin/me", status=200))
    service.execute(AdminCall(actor_user_id=actor, denied=True, path="/api/v1/admin/me", status=403))
    assert [(e.action, e.status, e.at, e.actor_user_id) for e in log.entries] == [
        (AuditAction.VIEW, 200, NOW, actor),
        (AuditAction.DENIED, 403, NOW, actor),
    ]
    assert log.entries[0].ip_hash is None and log.entries[0].target is None


def test_long_path_is_cut():
    entry = AuditEntry(id=uuid4(), at=NOW, actor_user_id=uuid4(), action=AuditAction.VIEW,
                       path="/" + "a" * 1000, status=200)
    assert len(entry.path) == MAX_PATH


def test_admin_me_has_nickname():
    user = uuid4()
    assert GetAdminMeService(FakeUserReader({user: "관리자"})).execute(user).nickname == "관리자"
    assert GetAdminMeService(FakeUserReader({})).execute(user).nickname is None


class FakeLlmCostReader(LlmCostReader):
    def __init__(self, rows: list[LlmCostRow]) -> None:
        self.rows = rows
        self.since: datetime | None = None

    def daily_by_kind(self, since: datetime) -> list[LlmCostRow]:
        self.since = since
        return self.rows


@pytest.mark.parametrize("period, start", [
    (ReportRange.TODAY, datetime(2026, 12, 16, tzinfo=SERVICE_TZ)),
    (ReportRange.DAYS_7, datetime(2026, 12, 10, tzinfo=SERVICE_TZ)),
    (ReportRange.DAYS_30, datetime(2026, 11, 17, tzinfo=SERVICE_TZ)),
])
def test_report_range_starts_at_korean_midnight(period, start):
    # NOW(UTC 12-16 00:00)는 한국 12-16 09:00이다. UTC 12-15 15:00 이전이면 한국 날짜는 하루 앞이다
    assert period.since(NOW) == start
    assert ReportRange.TODAY.since(datetime(2026, 12, 15, 14, 59, tzinfo=UTC)) == datetime(2026, 12, 15, tzinfo=SERVICE_TZ)


def test_llm_costs_sum_rows_in_range():
    rows = [LlmCostRow(day=date(2026, 12, 15), kind="plan", cost_usd=0.1, jobs=2, unreported_jobs=1),
            LlmCostRow(day=date(2026, 12, 16), kind="compose", cost_usd=0.2, jobs=1, unreported_jobs=0)]
    reader = FakeLlmCostReader(rows)
    report = GetLlmCostsService(reader, FixedClock()).execute("7d")
    assert reader.since == ReportRange.DAYS_7.since(NOW) == report.since
    assert (report.range, report.total_usd, report.rows) == ("7d", 0.3, rows)


def test_account_deletion_unlinks_actor_and_records_summary():
    from apps.admin.app.use_cases.deletion_use_cases import AuditAccountDeletionService

    log, uid = FakeAuditLog(), uuid4()
    log.add(AuditEntry(id=uuid4(), at=NOW, actor_user_id=uid, action=AuditAction.DENIED, path="/a", status=403))
    service = AuditAccountDeletionService(log)
    assert service.count(uid) == 1 and service.unlink(uid) == 1 and service.count(uid) == 0
    service.record(uid, {"editing_projects": 2, "editing_jobs": 3, "auth_sessions": 1, "r2_objects": 7,
                         "identity_users": 1}, "/api/v1/auth/me", NOW)
    entry = log.entries[-1]
    assert (entry.action, entry.actor_user_id, entry.target, entry.path) == (
        AuditAction.USER_DELETE, None, f"user:{uid}", "/api/v1/auth/me")
    assert entry.reason == "projects=2 jobs=3 sessions=1 r2=7"
