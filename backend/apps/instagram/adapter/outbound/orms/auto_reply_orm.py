"""instagram_auto_replies 테이블. 자동 응답 기록이며 사람이 쓴 본문은 저장하지 않는다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from core.matrix.grid_oracle_database_manager import Base


class InstagramAutoReplyOrm(Base):
    __tablename__ = "instagram_auto_replies"
    # DM 24시간 판정: 보낸 사람의 최근 기록
    __table_args__ = (Index("ix_instagram_auto_replies_sender_created", "sender_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # comment | dm
    source_id: Mapped[str] = mapped_column(String(255), unique=True)  # 댓글 id 또는 메시지 mid. 같은 것을 두 번 보내지 않는다
    sender_id: Mapped[str] = mapped_column(String(64))
    result: Mapped[str] = mapped_column(String(10))  # pending | sent | skipped | failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
