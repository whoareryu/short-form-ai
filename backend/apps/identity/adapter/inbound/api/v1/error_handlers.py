"""identity 도메인 오류 → HTTP 응답 변환. 로그인 리다이렉트 경로의 오류는 라우터가 직접 처리한다."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from apps.identity.domain.errors import (
    AccessRestricted,
    AccountBusy,
    IdentityError,
    InvalidNickname,
    InvalidProviderToken,
    NicknameTaken,
    OAuthFailed,
    ProviderNotConfigured,
    UserNotFound,
)

_STATUS = {
    InvalidProviderToken: status.HTTP_401_UNAUTHORIZED,
    OAuthFailed: status.HTTP_502_BAD_GATEWAY,  # 제공자와 통신하지 못했다
    ProviderNotConfigured: status.HTTP_503_SERVICE_UNAVAILABLE,  # 서버에 그 제공자의 앱 설정이 없다
    InvalidNickname: status.HTTP_422_UNPROCESSABLE_CONTENT,
    NicknameTaken: status.HTTP_409_CONFLICT,
    AccountBusy: status.HTTP_409_CONFLICT,  # 처리 중 작업이 있어 탈퇴를 막는다
    UserNotFound: status.HTTP_401_UNAUTHORIZED,  # 세션은 있는데 사용자가 없다
    AccessRestricted: status.HTTP_403_FORBIDDEN,  # 개발 중 허용 목록에 없는 계정
}
# 오류 이름은 클래스 이름이다. 허용 목록 거절만 세션 검사(core)와 같은 코드를 쓴다
_NAME = {AccessRestricted: "access_restricted"}


async def _handle_identity_error(request: Request, exc: Exception) -> JSONResponse:
    code = _STATUS.get(type(exc), status.HTTP_400_BAD_REQUEST)
    return JSONResponse(status_code=code, content={"error": _NAME.get(type(exc), type(exc).__name__), "detail": str(exc)})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(IdentityError, _handle_identity_error)
