"""AuditEntry → ORM."""

from apps.admin.adapter.outbound.orms.audit_log_orm import AdminAuditLogOrm
from apps.admin.domain.entities.audit_entry import AuditEntry


def to_orm(entry: AuditEntry) -> AdminAuditLogOrm:
    return AdminAuditLogOrm(
        id=entry.id, at=entry.at, actor_user_id=entry.actor_user_id, action=entry.action.value,
        target=entry.target, path=entry.path, status=entry.status, reason=entry.reason, ip_hash=entry.ip_hash,
    )
