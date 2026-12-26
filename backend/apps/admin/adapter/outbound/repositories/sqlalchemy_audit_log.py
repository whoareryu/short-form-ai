"""감사 로그 저장소. 더하기만 하고, 회원 삭제 때만 그 사용자를 끊는다."""

from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.orm_mappers.audit_log_orm_mapper import to_orm
from apps.admin.adapter.outbound.orms.audit_log_orm import AdminAuditLogOrm
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.domain.entities.audit_entry import AuditEntry


class SqlAlchemyAuditLog(AuditLog):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, entry: AuditEntry) -> None:
        self._session.add(to_orm(entry))
        self._session.flush()  # 같은 트랜잭션의 SQL 조회(삭제 결과 확인)에서도 보이게

    def count_actor(self, user_id: UUID) -> int:
        return self._session.scalar(select(func.count()).select_from(AdminAuditLogOrm)
                                    .where(AdminAuditLogOrm.actor_user_id == user_id)) or 0

    def unlink_actor(self, user_id: UUID) -> int:
        return self._session.execute(update(AdminAuditLogOrm).where(AdminAuditLogOrm.actor_user_id == user_id)
                                     .values(actor_user_id=None)).rowcount
