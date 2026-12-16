"""admin_alerts_sent 테이블. 보낸 슬랙 알림 기록, 6시간 중복 방지용이라 7일 뒤 지운다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from core.matrix.grid_oracle_database_manager import Base


class AdminSentAlertOrm(Base):
    __tablename__ = "admin_alerts_sent"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    rule: Mapped[str] = mapped_column(String(10))
    key: Mapped[str] = mapped_column(String(64))  # ip_hash, 없으면 ip_prefix
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)  # 읽기(6시간 안)와 정리(7일 전) 모두 sent_at 범위
