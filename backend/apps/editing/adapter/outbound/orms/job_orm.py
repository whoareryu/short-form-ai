"""editing_jobs 테이블."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.matrix.grid_oracle_database_manager import Base


class JobOrm(Base):
    __tablename__ = "editing_jobs"
    __table_args__ = (Index("ix_editing_jobs_status_available_at", "status", "available_at", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # 다른 Aggregate라 ForeignKey 없이 ID만 둔다
    project_id: Mapped[UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(Integer)
    max_attempts: Mapped[int] = mapped_column(Integer)
    worker_id: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 마지막 claim 시각
    # 작업자가 complete로 알린 claude 비용(USD). 옛 작업자·미완료는 NULL
    llm_cost_usd: Mapped[float | None] = mapped_column(Numeric(10, 4, asdecimal=False))
