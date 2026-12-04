"""로그인 API 응답 형식."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class MeResponse(BaseModel):
    id: UUID
    provider: Literal["google", "kakao"]
    name: str | None  # 제공자가 준 이름
    nickname: str | None  # 서비스에서 쓰는 이름. 정하기 전에는 null
    email: str | None


class SetNicknameRequest(BaseModel):
    nickname: str = Field(description="2~12자, 한글·영문·숫자·_")


class ErrorBody(BaseModel):
    error: str
    detail: str
