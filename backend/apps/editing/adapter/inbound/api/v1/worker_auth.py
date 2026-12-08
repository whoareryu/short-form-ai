"""작업자 내부 API 인증. X-Worker-Token 헤더를 설정된 토큰과 비교한다."""

import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from apps.editing.dependencies.editing_dependencies import get_worker_token


def require_worker_token(
    expected: Annotated[str, Depends(get_worker_token)],
    x_worker_token: Annotated[str | None, Header()] = None,
) -> None:
    """설정된 토큰이 비어 있거나 헤더와 다르면 401."""
    if not expected or x_worker_token is None or not hmac.compare_digest(
        x_worker_token.encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "작업자 토큰이 올바르지 않다")
