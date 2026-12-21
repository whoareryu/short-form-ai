"""admin_audit_logs 테이블. 보관 2년(설계 docs/design/admin-dashboard.md 2.4)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, SmallInteger, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from core.matrix.grid_oracle_database_manager import Base


class AdminAuditLogOrm(Base):
    __tablename__ = "admin_audit_logs"
    __table_args__ = (Index("ix_admin_audit_logs_actor_user_id_at", "actor_user_id", "at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # identity_users.id (BC 간 FK 없음). 회원 삭제(scripts/delete_user.py)가 끊은 행과 그 스크립트의 기록은 NULL
    actor_user_id: Mapped[UUID | None] = mapped_column(Uuid)
    action: Mapped[str] = mapped_column(String(20))
    target: Mapped[str | None] = mapped_column(String(100))
    path: Mapped[str] = mapped_column(String(512))
    status: Mapped[int] = mapped_column(SmallInteger)
    reason: Mapped[str | None] = mapped_column(String(100))
    ip_hash: Mapped[str | None] = mapped_column(String(32))
