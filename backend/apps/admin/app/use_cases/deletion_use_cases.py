"""회원 삭제 감사 유스케이스 구현."""

from datetime import datetime
from uuid import UUID, uuid4

from apps.admin.app.ports.input.deletion_use_cases import AuditAccountDeletion
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.domain.entities.audit_entry import AuditEntry
from apps.admin.domain.value_objects.audit_action import AuditAction

# reason(100자)에 남길 요약. 삭제 결과(summary)의 이름 → 짧은 이름
_REASON = {"editing_projects": "projects", "editing_jobs": "jobs", "auth_sessions": "sessions", "r2_objects": "r2"}
SUCCESS = 200


class AuditAccountDeletionService(AuditAccountDeletion):
    def __init__(self, log: AuditLog) -> None:
        self._log = log

    def count(self, user_id: UUID) -> int:
        return self._log.count_actor(user_id)

    def unlink(self, user_id: UUID) -> int:
        return self._log.unlink_actor(user_id)

    def record(self, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        reason = " ".join(f"{short}={summary.get(name, 0)}" for name, short in _REASON.items())
        self._log.add(AuditEntry(id=uuid4(), at=now, actor_user_id=None, action=AuditAction.USER_DELETE,
                                 path=path, status=SUCCESS, target=f"user:{user_id}", reason=reason[:100]))
