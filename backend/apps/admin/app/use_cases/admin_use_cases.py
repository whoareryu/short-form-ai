"""admin 유스케이스 구현."""

from uuid import UUID, uuid4

from apps.admin.app.dtos.admin_dtos import AdminCall, AdminMe, LlmCostReport
from apps.admin.app.ports.input.admin_use_cases import GetAdminMe, GetLlmCosts, RecordAdminCall
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.llm_cost_reader import LlmCostReader
from apps.admin.app.ports.output.user_reader import UserReader
from apps.admin.domain.entities.audit_entry import AuditEntry
from apps.admin.domain.value_objects.audit_action import AuditAction
from apps.admin.domain.value_objects.report_range import ReportRange


class RecordAdminCallService(RecordAdminCall):
    def __init__(self, log: AuditLog, clock: Clock) -> None:
        self._log = log
        self._clock = clock

    def execute(self, call: AdminCall) -> None:
        reveal = call.reveal_target is not None and not call.denied
        action = AuditAction.DENIED if call.denied else AuditAction.REVEAL_EMAIL if reveal else AuditAction.VIEW
        self._log.add(AuditEntry(
            id=uuid4(), at=self._clock.now(), actor_user_id=call.actor_user_id,
            action=action, path=call.path, status=call.status,
            target=f"user:{call.reveal_target}" if reveal else None, reason=call.reason if reveal else None,
            ip_hash=call.ip_hash,
        ))


class GetAdminMeService(GetAdminMe):
    def __init__(self, users: UserReader) -> None:
        self._users = users

    def execute(self, user_id: UUID) -> AdminMe:
        return AdminMe(id=user_id, nickname=self._users.nickname(user_id))


class GetLlmCostsService(GetLlmCosts):
    def __init__(self, costs: LlmCostReader, clock: Clock) -> None:
        self._costs = costs
        self._clock = clock

    def execute(self, period: str) -> LlmCostReport:
        since = ReportRange(period).since(self._clock.now())
        rows = self._costs.daily_by_kind(since)
        total = round(sum(r.cost_usd for r in rows), 4)
        return LlmCostReport(range=period, since=since, total_usd=total, rows=rows)
