"""admin 유스케이스 입출력."""

from uuid import UUID

from pydantic import BaseModel


class AdminCall(BaseModel):
    """관리자 API 호출 한 번. 관리자 판정을 거친 호출만 남긴다(로그인 전 401은 사용자가 없다)."""

    actor_user_id: UUID
    denied: bool
    path: str
    status: int


class AdminMe(BaseModel):
    id: UUID
    nickname: str | None
