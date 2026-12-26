"""admin BC의 회원 삭제 조립. core의 AccountDataEraser를 감사 로그 유스케이스로 구현한다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.repositories.sqlalchemy_audit_log import SqlAlchemyAuditLog
from apps.admin.app.ports.input.deletion_use_cases import AuditAccountDeletion
from apps.admin.app.use_cases.deletion_use_cases import AuditAccountDeletionService
from core.matrix.grid_smith_erasure_manager import AccountDataEraser

UNLINKED = "admin_audit_logs_unlinked"


def _audit(db: Session) -> AuditAccountDeletion:
    return AuditAccountDeletionService(SqlAlchemyAuditLog(db))


class AdminAccountEraser(AccountDataEraser):
    """감사 로그는 보존 기록이라 행은 두고 사용자만 끊는다. 다 지운 뒤 삭제 결과를 한 줄 남긴다."""

    def busy(self, db: Session, user_id: UUID) -> bool:
        return False

    def count(self, db: Session, user_id: UUID) -> dict[str, int]:
        return {UNLINKED: _audit(db).count(user_id)}

    def erase(self, db: Session, user_id: UUID) -> dict[str, int]:
        return {UNLINKED: _audit(db).unlink(user_id)}

    def erased(self, db: Session, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        _audit(db).record(user_id, summary, path, now)
