"""오류 응답 형식. 실제 본문은 error_handlers와 core의 HTTP 매니저가 만든다."""

from typing import Any

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    error: str  # 오류 이름(예: ProjectNotFound)
    detail: str


class ValidationErrorItem(BaseModel):
    loc: list[str | int]
    msg: str
    type: str
    ctx: dict[str, Any] | None = None  # 제약이 있을 때만 온다


class ValidationErrorResponse(BaseModel):
    """422. 요청 검증 오류(error=ValidationError)는 detail이 배열, 도메인 검증 오류는 문자열이다."""

    error: str
    detail: list[ValidationErrorItem] | str
