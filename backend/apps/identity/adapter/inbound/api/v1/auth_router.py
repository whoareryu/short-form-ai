"""로그인 API 라우터. 제공자 동의 화면으로 보내고, 콜백에서 세션 쿠키를 발급한다."""

import hmac
import secrets
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse

from apps.identity.adapter.inbound.api.schemas.auth_schemas import ErrorBody, MeResponse, SetNicknameRequest
from apps.identity.adapter.inbound.mappers.auth_mappers import to_me_response
from apps.identity.app.ports.input.auth_use_cases import CompleteLogin, GetMe, Logout, SetNickname, StartLogin
from apps.identity.dependencies.identity_dependencies import (
    CurrentUserIdDep,
    clear_session_cookie,
    get_complete_login,
    get_frontend_url,
    get_get_me,
    get_logout,
    get_secure_cookies,
    get_set_nickname,
    get_start_login,
    session_token,
    set_session_cookie,
)
from apps.identity.domain.errors import IdentityError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

STATE_COOKIE = "cutpick_oauth_state"
NEXT_COOKIE = "cutpick_oauth_next"
COOKIE_PATH = "/api/v1/auth"
STATE_SECONDS = 600
ProviderName = Literal["google", "kakao"]


def safe_next(value: str | None) -> str:
    """같은 사이트 안의 경로만 받는다(오픈 리다이렉트 방지). 쿠키에 담으므로 출력 가능한 ASCII만 받는다."""
    if (value and value.startswith("/") and not value.startswith("//") and "\\" not in value
            and value.isascii() and value.isprintable()):
        return value
    return "/"


def _login_error(frontend: str, code: str, next_path: str) -> RedirectResponse:
    res = RedirectResponse(f"{frontend}/login?error={code}&next={quote(next_path)}", status.HTTP_302_FOUND)
    _clear_state(res)
    return res


def _clear_state(res: Response) -> None:
    for name in (STATE_COOKIE, NEXT_COOKIE):
        res.delete_cookie(name, path=COOKIE_PATH)


# login·callback은 브라우저가 이동하는 주소라 API 문서에 싣지 않는다(오류도 화면으로 리다이렉트한다)
@router.get("/{provider}/login", response_class=RedirectResponse, include_in_schema=False)
def login(
    provider: ProviderName,
    use_case: Annotated[StartLogin, Depends(get_start_login)],
    frontend: Annotated[str, Depends(get_frontend_url)],
    secure: Annotated[bool, Depends(get_secure_cookies)],
    next: str = "/",
) -> RedirectResponse:
    next_path = safe_next(next)
    state = secrets.token_urlsafe(32)
    try:
        url = use_case.execute(provider, state)
    except IdentityError:
        return _login_error(frontend, "failed", next_path)
    res = RedirectResponse(url, status.HTTP_302_FOUND)
    for name, value in ((STATE_COOKIE, state), (NEXT_COOKIE, next_path)):
        res.set_cookie(name, value, max_age=STATE_SECONDS, path=COOKIE_PATH, secure=secure,
                       httponly=True, samesite="lax")
    return res


@router.get("/{provider}/callback", response_class=RedirectResponse, include_in_schema=False)
def callback(
    provider: ProviderName,
    request: Request,
    use_case: Annotated[CompleteLogin, Depends(get_complete_login)],
    frontend: Annotated[str, Depends(get_frontend_url)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    next_path = safe_next(request.cookies.get(NEXT_COOKIE))
    expected = request.cookies.get(STATE_COOKIE)
    if error:  # 사용자가 동의 화면에서 취소했다(access_denied 등)
        return _login_error(frontend, "cancelled", next_path)
    if not expected or not state or not hmac.compare_digest(expected.encode(), state.encode()):
        return _login_error(frontend, "expired", next_path)  # state 쿠키가 없거나(10분 지남) 다르다
    if not code:
        return _login_error(frontend, "failed", next_path)
    try:
        token = use_case.execute(provider, code)
    except IdentityError:
        return _login_error(frontend, "failed", next_path)
    res = RedirectResponse(frontend + next_path, status.HTTP_302_FOUND)
    _clear_state(res)
    set_session_cookie(res, token)
    return res


@router.get("/me", responses={401: {"model": ErrorBody, "description": "로그인 필요"}})
def me(user_id: CurrentUserIdDep, use_case: Annotated[GetMe, Depends(get_get_me)]) -> MeResponse:
    return to_me_response(use_case.execute(user_id))


@router.put("/me/nickname", responses={
    401: {"model": ErrorBody, "description": "로그인 필요"},
    409: {"model": ErrorBody, "description": "다른 사용자가 쓰는 닉네임"},
    422: {"description": "닉네임 규칙 위반(2~12자, 한글·영문·숫자·_)"},
})
def set_nickname(
    req: SetNicknameRequest, user_id: CurrentUserIdDep,
    use_case: Annotated[SetNickname, Depends(get_set_nickname)],
) -> MeResponse:
    return to_me_response(use_case.execute(user_id, req.nickname))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, use_case: Annotated[Logout, Depends(get_logout)]) -> Response:
    token = session_token(request)
    if token:
        use_case.execute(token)
    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(res)
    return res
