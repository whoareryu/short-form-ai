"""고객 정보 유스케이스 입출력. 이름·파일 이름·자막·요청문은 어디에도 두지 않는다(설계 2.2)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class CustomerStats(BaseModel):
    projects: int
    video_projects: int
    photo_projects: int
    done: int
    failed: int
    shorts: int  # done 프로젝트의 숏폼 수 합
    uploaded_bytes: int
    live_sessions: int


class CustomerRecord(BaseModel):
    """읽기 포트가 돌려주는 한 사용자. 이메일 원문이 들어 있어 응답으로 그대로 내보내지 않는다."""

    id: UUID
    nickname: str | None
    email: str | None
    provider: str
    created_at: datetime
    last_login_at: datetime
    last_active_at: datetime  # 프로젝트 최근 갱신, 없으면 최근 로그인
    stats: CustomerStats


class Customer(BaseModel):
    """화면에 보내는 한 사용자. 이메일은 가린 값만."""

    id: UUID
    nickname: str | None
    email_masked: str | None
    provider: str
    created_at: datetime
    last_login_at: datetime
    last_active_at: datetime
    stats: CustomerStats


class CustomerPage(BaseModel):
    items: list[Customer]
    next_cursor: str | None


class CustomerProject(BaseModel):
    id: UUID
    kind: str
    status: str
    failed_stage: str | None
    created_at: datetime


class CustomerDetail(BaseModel):
    customer: Customer
    projects: list[CustomerProject]


class RevealEmail(BaseModel):
    user_id: UUID


class RevealedEmail(BaseModel):
    email: str | None
