"""감사 로그 저장소. 더하기만 한다."""

from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.orm_mappers.audit_log_orm_mapper import to_orm
from apps.admin.app.ports.output.audit_log import AuditLog
from apps.admin.domain.entities.audit_entry import AuditEntry


class SqlAlchemyAuditLog(AuditLog):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, entry: AuditEntry) -> None:
        self._session.add(to_orm(entry))
