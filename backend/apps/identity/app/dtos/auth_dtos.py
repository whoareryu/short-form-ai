"""identity 유스케이스 입출력."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ProviderProfile(BaseModel):
    """제공자가 알려 준 사용자 정보."""

    subject: str
    email: str | None
    name: str | None


class UserDto(BaseModel):
    id: UUID
    provider: str
    name: str | None
    nickname: str | None
    email: str | None


class SessionDto(BaseModel):
    token: str
    expires_at: datetime


class TokenLoginDto(BaseModel):
    session_token: str
    expires_at: datetime
    user: UserDto


class PruneAccountsDto(BaseModel):
    deleted: int
    skipped: int  # 처리 중 작업이 있어 건너뛴 계정
