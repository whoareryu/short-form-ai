"""admin API 요청·응답 형식."""

from uuid import UUID

from pydantic import BaseModel


class AdminMeResponse(BaseModel):
    """관리자면 200. 아니면 403 admin_only, 로그인하지 않았으면 401."""

    id: UUID
    nickname: str | None
