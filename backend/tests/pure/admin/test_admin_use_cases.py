"""admin 유스케이스 테스트. 대역은 output port만."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from apps.admin.app.dtos.admin_dtos import AdminCall
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.user_reader import UserReader
from apps.admin.app.use_cases.admin_use_cases import GetAdminMeService, RecordAdminCallService
from apps.admin.domain.entities.audit_entry import MAX_PATH, AuditEntry
from apps.admin.domain.value_objects.audit_action import AuditAction

NOW = datetime(2026, 12, 16, tzinfo=UTC)


class FakeAuditLog(AuditLog):
    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    def add(self, entry: AuditEntry) -> None:
        self.entries.append(entry)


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
