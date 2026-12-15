"""admin 유스케이스 구현."""

from uuid import UUID, uuid4

from apps.admin.app.dtos.admin_dtos import AdminCall, AdminMe
from apps.admin.app.ports.input.admin_use_cases import GetAdminMe, RecordAdminCall
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.user_reader import UserReader
from apps.admin.domain.entities.audit_entry import AuditEntry
from apps.admin.domain.value_objects.audit_action import AuditAction


class RecordAdminCallService(RecordAdminCall):
    def __init__(self, log: AuditLog, clock: Clock) -> None:
        self._log = log
        self._clock = clock

    def execute(self, call: AdminCall) -> None:
        action = AuditAction.DENIED if call.denied else AuditAction.VIEW
        self._log.add(AuditEntry(
            id=uuid4(), at=self._clock.now(), actor_user_id=call.actor_user_id,
            action=action, path=call.path, status=call.status,
        ))


class GetAdminMeService(GetAdminMe):
    def __init__(self, users: UserReader) -> None:
        self._users = users

    def execute(self, user_id: UUID) -> AdminMe:
        return AdminMe(id=user_id, nickname=self._users.nickname(user_id))
