"""identity 유스케이스 입출력."""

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
