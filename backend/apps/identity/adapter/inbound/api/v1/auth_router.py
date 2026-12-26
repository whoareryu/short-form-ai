"""로그인 API 라우터. 웹은 제공자 동의 화면으로 보내고 콜백에서 세션 쿠키를 발급한다.
앱은 SDK가 받은 토큰을 `/{provider}/token`에 보내 본문으로 세션 토큰을 받는다."""

import hmac
import secrets
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse

from apps.identity.adapter.inbound.api.schemas.auth_schemas import (
    DeleteMeRequest,
    ErrorBody,
    MeResponse,
    SetNicknameRequest,
    TokenLoginRequest,
    TokenLoginResponse,
)
from apps.identity.adapter.inbound.mappers.auth_mappers import to_me_response, to_token_login_response
from apps.identity.app.ports.input.account_use_cases import DeleteAccount
from apps.identity.app.ports.input.auth_use_cases import (
    CompleteLogin,
    GetMe,
    Logout,
    SetNickname,
    StartLogin,
    TokenLogin,
)
from apps.identity.dependencies.identity_dependencies import (
    CurrentUserIdDep,
    clear_session_cookie,
    get_complete_login,
    get_delete_account,
    get_frontend_url,
    get_get_me,
    get_logout,
    get_secure_cookies,
    get_set_nickname,
    get_start_login,
    get_token_login,
    session_token,
    set_session_cookie,
)
from apps.identity.domain.errors import AccessRestricted, IdentityError, InvalidProviderToken, OAuthFailed

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

STATE_COOKIE = "cutpick_oauth_state"
NEXT_COOKIE = "cutpick_oauth_next"
VERIFIER_COOKIE = "cutpick_oauth_verifier"  # PKCE code_verifier. state와 같은 수명·속성
COOKIE_PATH = "/api/v1/auth"
STATE_SECONDS = 600
ProviderName = Literal["google", "kakao"]


def safe_next(value: str | None) -> str:
    """같은 사이트 안의 경로만 받는다(오픈 리다이렉트 방지). 쿠키에 담으므로 출력 가능한 ASCII만 받는다."""
    if (value and value.startswith("/") and not value.startswith("//") and "\\" not in value
            and value.isascii() and value.isprintable()):
        return value
    return "/"


def _mark(request: Request, event: str, email: str | None = None) -> None:
    """방문 로그(core 미들웨어)가 읽는 보안 이벤트. 웹 콜백은 302라 상태 코드로는 실패가 보이지 않는다."""
    request.state.security_event = event
    if event == "login_denied":
        request.state.security_email = email  # 미들웨어가 해시와 가린 값으로 바꿔 남긴다


def _mark_error(request: Request, exc: IdentityError) -> None:
    if isinstance(exc, AccessRestricted):
        _mark(request, "login_denied", exc.email)
    elif isinstance(exc, InvalidProviderToken):
        _mark(request, "token_invalid")
    elif isinstance(exc, OAuthFailed):
        _mark(request, "oauth_failed")


def _login_error(frontend: str, code: str, next_path: str) -> RedirectResponse:
    res = RedirectResponse(f"{frontend}/login?error={code}&next={quote(next_path)}", status.HTTP_302_FOUND)
    _clear_state(res)
    return res


def _clear_state(res: Response) -> None:
    for name in (STATE_COOKIE, NEXT_COOKIE, VERIFIER_COOKIE):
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
    verifier = secrets.token_urlsafe(64)  # 86자(RFC 7636: 43~128자)
    try:
        url = use_case.execute(provider, state, verifier)
    except IdentityError:
        return _login_error(frontend, "failed", next_path)
    res = RedirectResponse(url, status.HTTP_302_FOUND)
    for name, value in ((STATE_COOKIE, state), (NEXT_COOKIE, next_path), (VERIFIER_COOKIE, verifier)):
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
    verifier = request.cookies.get(VERIFIER_COOKIE)
    if error:  # 사용자가 동의 화면에서 취소했다(access_denied 등)
        return _login_error(frontend, "cancelled", next_path)
    if not expected or not state or not hmac.compare_digest(expected.encode(), state.encode()) or not verifier:
        _mark(request, "oauth_expired")
        return _login_error(frontend, "expired", next_path)  # state·verifier 쿠키가 없거나(10분 지남) 다르다
    if not code:
        _mark(request, "oauth_failed")
        return _login_error(frontend, "failed", next_path)
    try:
        token = use_case.execute(provider, code, verifier)
    except AccessRestricted as e:  # 개발 중 허용 목록에 없는 계정. 세션을 만들지 않는다
        _mark_error(request, e)
        return _login_error(frontend, "access_restricted", next_path)
    except IdentityError as e:
        _mark_error(request, e)
        return _login_error(frontend, "failed", next_path)
    res = RedirectResponse(frontend + next_path, status.HTTP_302_FOUND)
    _clear_state(res)
    set_session_cookie(res, token)
    return res


@router.post("/{provider}/token", responses={
    401: {"model": ErrorBody, "description": "무효·만료이거나 우리 앱이 받은 토큰이 아님"},
    403: {"model": ErrorBody, "description": "개발 중 허용 목록에 없는 계정(error: access_restricted)"},
    422: {"description": "요청 검증 실패(provider는 google·kakao, token 1~4096자)"},
    502: {"model": ErrorBody, "description": "제공자와 통신 실패"},
    503: {"model": ErrorBody, "description": "서버에 그 제공자의 앱 로그인 설정이 없음"},
})
def token_login(
    provider: ProviderName, req: TokenLoginRequest, request: Request, response: Response,
    use_case: Annotated[TokenLogin, Depends(get_token_login)],
) -> TokenLoginResponse:
    """앱 로그인. 쿠키는 굽지 않고 본문으로 세션 토큰을 준다."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return to_token_login_response(use_case.execute(provider, req.token))
    except IdentityError as e:  # 응답은 오류 처리기가 만든다. 여기서는 방문 로그 이벤트만 적는다
        _mark_error(request, e)
        raise


@router.get("/me", responses={
    401: {"model": ErrorBody, "description": "로그인 필요"},
    403: {"model": ErrorBody, "description": "개발 중 허용 목록에 없는 계정(error: access_restricted)"},
})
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


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT, responses={
    401: {"model": ErrorBody, "description": "로그인 필요"},
    409: {"model": ErrorBody, "description": "처리 중인 영상 작업이 있음(error: AccountBusy). 작업이 끝난 뒤 다시 시도"},
    422: {"description": "확인 문구가 '탈퇴'가 아님"},
})
def delete_me(
    req: DeleteMeRequest, request: Request, user_id: CurrentUserIdDep,
    use_case: Annotated[DeleteAccount, Depends(get_delete_account)],
) -> Response:
    """탈퇴. 계정과 프로젝트·영상을 바로 지우고 되돌릴 수 없다. 세션 쿠키를 지운다(앱 세션도 함께 사라진다)."""
    use_case.execute(user_id, request.url.path)
    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(res)
    return res


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, use_case: Annotated[Logout, Depends(get_logout)]) -> Response:
    token = session_token(request)
    if token:
        use_case.execute(token)
    res = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(res)
    return res
