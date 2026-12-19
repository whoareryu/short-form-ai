"""editing_projects 테이블."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text, false, text, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.matrix.grid_oracle_database_manager import Base


class ProjectOrm(Base):
    __tablename__ = "editing_projects"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(index=True)  # identity_users.id (BC 간 FK 없음)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(40))
    media_kind: Mapped[str | None] = mapped_column(String(20))
    persons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    protagonist_person_ids: Mapped[list[str]] = mapped_column(JSONB)
    blur_enabled: Mapped[bool] = mapped_column(Boolean)
    reframe_enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())  # 기존 행은 참
    transcript: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    shorts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    end_card: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # {"channel_name", "video_url"}, 기존 행은 NULL
    kind: Mapped[str] = mapped_column(String(20), server_default="video")  # video | photo | travel | travel_video | vlog
    prompt: Mapped[str | None] = mapped_column(Text)  # 사진 프로젝트의 홍보 요청문, 여행일지의 메모, 영상의 숏폼 지시 문장
    # plan이 지시 문장을 얼마나 따랐는지 {"status", "note"}. 지시가 없거나 옛 작업자·기존 행은 NULL
    prompt_note: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # 여행일지에서 도시 이름을 글·영상에 쓸지. 다른 종류와 기존 행은 거짓. 위치는 도시 이름만 다루고 좌표는 두지 않는다
    show_place: Mapped[bool] = mapped_column(Boolean, server_default=false())
    photos: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )  # [{"name","content_type","size_bytes"}], 영상 프로젝트는 []
    failure_code: Mapped[str | None] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    failed_stage: Mapped[str | None] = mapped_column(String(20))
    retry_count: Mapped[int] = mapped_column(Integer)  # 사용자 재시도 횟수
    rerender_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 훅 제목 재렌더 실패 시각
    # AI 개선(평가 세트·학습)에 쓰는 동의. 기본 꺼짐, 기존 행도 꺼짐
    training_consent: Mapped[bool] = mapped_column(Boolean, server_default=false())
    training_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 마지막으로 동의한 시각
    # 철회한 시각. 다시 동의하면 NULL
    training_consent_withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
