"""editing_short_feedback, editing_short_downloads 테이블."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.matrix.grid_oracle_database_manager import Base

# 같은 BC 안이라 FK를 둔다. 프로젝트 행이 지워지면 평가·다운로드 기록도 함께 지운다
_PROJECT_ID = "editing_projects.id"


class ShortFeedbackOrm(Base):
    """숏폼마다 소유자의 평가 하나. 다시 보내면 덮어쓴다."""

    __tablename__ = "editing_short_feedback"

    project_id: Mapped[UUID] = mapped_column(ForeignKey(_PROJECT_ID, ondelete="CASCADE"), primary_key=True)
    short_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    rating: Mapped[str] = mapped_column(String(10))  # good | bad
    reasons: Mapped[list[str]] = mapped_column(JSONB)  # 아쉬워요 이유들, 좋아요면 []
    note: Mapped[str | None] = mapped_column(Text)  # 선택 메모(300자), 자유 글
    output_name: Mapped[str] = mapped_column(String(255))  # 평가한 렌더의 출력 이름
    rendered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 평가한 렌더의 시각
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)  # 관리자 최근 목록


class ShortDownloadOrm(Base):
    """숏폼마다 다운로드 누른 횟수와 처음·마지막 시각."""

    __tablename__ = "editing_short_downloads"

    project_id: Mapped[UUID] = mapped_column(ForeignKey(_PROJECT_ID, ondelete="CASCADE"), primary_key=True)
    short_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
