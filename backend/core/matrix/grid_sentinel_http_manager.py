"""전역 HTTP 매니저. 오류 본문 형식, 본문 크기 상한, CORS, Origin 검사, 처리되지 않은 오류, 보안 머리말을 맡는다."""

import hmac
import logging
import re
from collections.abc import Mapping
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.matrix.grid_keymaker_secret_manager import Settings
from core.matrix.grid_zion_session_manager import SESSION_COOKIE, AccessRestricted, AdminOnly, Unauthenticated

INTERNAL_PREFIX = "/api/v1/internal/"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # 브라우저는 http 응답의 HSTS를 무시하므로 로컬 http 개발에는 영향이 없다
    "Strict-Transport-Security": "max-age=63072000",
}
NO_STORE_PATHS = ("/api/v1/auth/me",)
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# Origin 검사에서 뺀다: 작업자(X-Worker-Token)와 메타 웹훅(서명 검증)은 쿠키 세션을 쓰지 않는다
ORIGIN_EXEMPT_PREFIXES = (INTERNAL_PREFIX, "/api/instagram/webhook")
NO_STORE_PREFIXES = ("/api/v1/admin/",)
logger = logging.getLogger(__name__)


def is_worker(headers: Headers, worker_token: bytes) -> bool:
    """X-Worker-Token이 설정된 작업자 토큰과 맞는지. 토큰이 비어 있으면 아무도 작업자가 아니다."""
    token = headers.get("x-worker-token", "").encode()
    return bool(worker_token) and hmac.compare_digest(token, worker_token)


def error_response(status_code: int, error: str, detail: object, headers: Mapping[str, str] | None = None) -> JSONResponse:
    """모든 오류 응답의 본문은 {"error", "detail"}이다."""
    return JSONResponse(status_code=status_code, content={"error": error, "detail": detail}, headers=headers)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # input은 큰 요청을 그대로 되돌려 줄 수 있어 뺀다
    errors = [{k: v for k, v in e.items() if k != "input"} for e in exc.errors()]
    detail = jsonable_encoder(errors, custom_encoder={Exception: str})
    return error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, "ValidationError", detail)


async def _unauthenticated(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_401_UNAUTHORIZED, "Unauthenticated", str(exc))


async def _access_restricted(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_403_FORBIDDEN, "access_restricted", str(exc))


async def _admin_only(request: Request, exc: Exception) -> JSONResponse:
    # access_restricted와 이름을 나눈다. 화면은 access_restricted만 로그인 안내로 보낸다
    return error_response(status.HTTP_403_FORBIDDEN, "admin_only", str(exc))


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    return error_response(exc.status_code, "HTTPError", exc.detail, exc.headers)


class CatchAllMiddleware:
    """처리되지 않은 예외를 500 JSON으로 바꾼다. CORS 안쪽에 두어 응답에 CORS 헤더가 붙게 한다."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            logger.exception("처리되지 않은 오류: %s %s", scope["method"], scope["path"])
            if started:
                raise
            await error_response(500, "InternalError", "서버 오류")(scope, receive, send)


class BodyLimitMiddleware:
    """본문이 상한을 넘으면 413. Content-Length를 먼저 보고, 없으면 읽으면서 센다.

    internal 경로의 큰 상한은 작업자 토큰이 맞을 때만 쓴다. 본문 파싱이 인증보다 먼저라서다.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int, internal_max_bytes: int, worker_token: str) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.internal_max_bytes = internal_max_bytes
        self.worker_token = worker_token.encode()

    def _is_worker(self, headers: Headers) -> bool:
        return is_worker(headers, self.worker_token)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        internal = scope["path"].startswith(INTERNAL_PREFIX) and self._is_worker(headers)
        limit = self.internal_max_bytes if internal else self.max_bytes
        detail = f"요청 본문은 {limit}바이트 이하"
        length = headers.get("content-length", "")
        if length.isdigit() and int(length) > limit:
            return await error_response(413, "HTTPError", detail)(scope, receive, send)
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, detail)  # 본문을 읽는 라우트에서 위 오류 처리기로 간다
            return message

        await self.app(scope, limited_receive, send)


class SecurityHeadersMiddleware:
    """모든 응답에 보안 머리말을, 로그인 정보·관리 응답에는 Cache-Control: no-store를 붙인다.

    라우트가 이미 정한 머리말은 덮어쓰지 않는다.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        no_store = path in NO_STORE_PATHS or path.startswith(NO_STORE_PREFIXES)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if no_store:
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _origin_of(url: str) -> str | None:
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else None


class OriginCheckMiddleware:
    """쿠키 세션으로 상태를 바꾸는 요청(POST·PUT·PATCH·DELETE)은 허용 출처에서 온 것만 받는다(CSRF 방어).

    Origin을 보고, 없으면 Referer의 출처를 본다. 허용 출처는 CORS와 같다(cors_origins, cors_origin_regex).
    세션 쿠키가 없는 요청(Bearer만 쓰는 앱, 로그인 전)은 위조로 얻을 권한이 없어 보지 않는다.
    Origin과 Referer가 둘 다 없으면 통과시킨다. 브라우저는 교차 출처 POST에 Origin을 늘 붙이므로
    이런 요청은 브라우저 밖 클라이언트이고, 그 클라이언트는 쿠키를 스스로 갖고 있다.
    """

    def __init__(self, app: ASGIApp, *, origins: list[str], origin_regex: str) -> None:
        self.app = app
        self.origins = frozenset(origins)
        self.origin_regex = re.compile(origin_regex) if origin_regex else None

    def _allowed(self, origin: str) -> bool:
        return origin in self.origins or bool(self.origin_regex and self.origin_regex.fullmatch(origin))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] != "http" or scope["method"] not in UNSAFE_METHODS
                or scope["path"].startswith(ORIGIN_EXEMPT_PREFIXES)):
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        if SESSION_COOKIE not in Request(scope).cookies:
            return await self.app(scope, receive, send)
        origin = headers.get("origin")
        if origin is None and (referer := headers.get("referer")) is not None:
            origin = _origin_of(referer) or ""
        if origin is not None and not self._allowed(origin):
            return await error_response(403, "origin_forbidden", "허용되지 않은 출처의 요청")(scope, receive, send)
        await self.app(scope, receive, send)


def install_http(app: FastAPI, settings: Settings) -> None:
    """나중에 추가한 미들웨어가 바깥쪽이다: 보안 머리말 → CORS → Origin 검사 → 본문 상한 → 예외 → 라우터."""
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(Unauthenticated, _unauthenticated)
    app.add_exception_handler(AccessRestricted, _access_restricted)
    app.add_exception_handler(AdminOnly, _admin_only)
    app.add_middleware(CatchAllMiddleware)
    app.add_middleware(
        BodyLimitMiddleware,
        max_bytes=settings.max_request_bytes,
        internal_max_bytes=settings.max_internal_request_bytes,
        worker_token=settings.worker_token.get_secret_value(),
    )
    app.add_middleware(  # CORS 안쪽: 403에도 허용 출처면 CORS 헤더가 붙는다
        OriginCheckMiddleware, origins=settings.cors_origins, origin_regex=settings.cors_origin_regex,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex or None,
        allow_credentials=True,  # 로그인 세션 쿠키
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SecurityHeadersMiddleware)  # 가장 바깥: CORS 사전 요청과 500 응답에도 붙는다
