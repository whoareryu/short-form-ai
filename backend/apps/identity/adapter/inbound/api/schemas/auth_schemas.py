"""로그인 API 응답 형식."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MeResponse(BaseModel):
    id: UUID
    provider: Literal["google", "kakao"]
    name: str | None  # 제공자가 준 이름
    nickname: str | None  # 서비스에서 쓰는 이름. 정하기 전에는 null
    email: str | None
    is_admin: bool  # ADMIN_EMAILS에 든 계정인가. 목록 자체는 내보내지 않는다


class SetNicknameRequest(BaseModel):
    nickname: str = Field(description="2~12자, 한글·영문·숫자·_")


class ErrorBody(BaseModel):
    error: str
    detail: str


class TokenLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=4096, description="앱 SDK가 받은 토큰. 구글은 ID 토큰, 카카오는 액세스 토큰")


class TokenLoginResponse(BaseModel):
    session_token: str = Field(description="이후 요청에 `Authorization: Bearer <session_token>`으로 보낸다")
    expires_at: datetime
    user: MeResponse



class DeleteMeRequest(BaseModel):
    confirm: Literal["탈퇴"] = Field(description="확인 문구. 정확히 '탈퇴'여야 지운다")
