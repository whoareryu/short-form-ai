"""전역 방문 로그 매니저. API 요청과 화면 비콘을 access_logs에 한 줄씩 남긴다(docs/design/admin-dashboard.md 4장).

- 응답이 나간 뒤 따로 연 세션으로 넣는다. 기록이 실패하면 경고 로그만 남기고 응답에는 영향이 없다.
- 원문 IP는 저장하지 않는다: `ip_hash` = HMAC-SHA256(IP 하위 키, IP) 앞 32자, `ip_prefix` = IPv4 /24·IPv6 /48.
- 하위 키는 용도별로 HMAC-SHA256(ACCESS_LOG_IP_KEY, 라벨)이다(IP `cutpick/ip-hash/v2`, 이메일 `cutpick/email-hash/v2`).
  2026-12-21 전의 해시(v1, 비밀을 바로 쓴 HMAC)와는 이어지지 않는다.
- 라우터는 `request.state.security_event`(로그인 거절이면 `security_email`도)만 적고 이 모듈을 import하지 않는다.
"""

import hashlib
import hmac
import ipaddress
import logging
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Index, Integer, SmallInteger, String, Uuid, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.matrix.grid_keymaker_secret_manager import Settings, get_settings
from core.matrix.grid_oracle_database_manager import Base, SessionDep, get_session_factory
from core.matrix.grid_sentinel_http_manager import INTERNAL_PREFIX, is_worker
from core.matrix.grid_zion_session_manager import SESSION_USER_ID

logger = logging.getLogger(__name__)

# 라우터가 request.state에 적는 이름. 값은 login_denied·oauth_failed·oauth_expired·token_invalid
SECURITY_EVENT = "security_event"
SECURITY_EMAIL = "security_email"  # 로그인 거절 때 입력된 이메일. 해시와 가린 값만 저장한다
# 비콘 라우트가 미들웨어에 알리는 이름(이 모듈 안에서만 쓴다)
_BEACON = "access_beacon"  # {"path", "referrer_host"}
_SKIP = "access_skip"  # 분당 상한을 넘어 버린 비콘

HASH_CHARS = 32
IP_HASH_LABEL = b"cutpick/ip-hash/v2"
EMAIL_HASH_LABEL = b"cutpick/email-hash/v2"
MAX_PATH = 512
MAX_UA = 200
BEACON_MAX_BYTES = 1024
BEACON_PER_MINUTE = 60


class AccessLogOrm(Base):
    __tablename__ = "access_logs"
    __table_args__ = (
        Index("ix_access_logs_ip_hash_at", "ip_hash", "at"),
        Index("ix_access_logs_status_at", "status", "at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(MAX_PATH))  # 질의 문자열 제외. 비콘이면 화면 경로
    route: Mapped[str | None] = mapped_column(String(MAX_PATH))  # FastAPI 경로 틀. 없으면 404 판정
    status: Mapped[int] = mapped_column(SmallInteger)
    duration_ms: Mapped[int] = mapped_column(Integer)
    ip_hash: Mapped[str | None] = mapped_column(String(HASH_CHARS))
    ip_prefix: Mapped[str | None] = mapped_column(String(64))
    country: Mapped[str | None] = mapped_column(String(8))  # CF-IPCountry
    ua: Mapped[str | None] = mapped_column(String(MAX_UA))
    user_id: Mapped[UUID | None] = mapped_column(Uuid)  # 세션이 확인된 경우만 (BC 간 FK 없음)
    event: Mapped[str | None] = mapped_column(String(20))
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # 로그인 거절: email_hash, email_masked
    referrer_host: Mapped[str | None] = mapped_column(String(255))  # 비콘만
    source: Mapped[str] = mapped_column(String(10))  # api·beacon


# --- IP와 이메일: 원문을 남기지 않는 값 ---


def client_ip(headers: Headers, client_host: str | None) -> str | None:
    """CF-Connecting-IP가 먼저다. 요청은 모두 cloudflared에서 오고 포트는 127.0.0.1에만 열려 헤더를 꾸밀 길이 없다."""
    return headers.get("cf-connecting-ip", "").strip() or client_host


def ip_prefix(ip: str | None) -> str | None:
    """IPv4는 /24, IPv6는 /48 대역. IP가 아니면(테스트 클라이언트 등) None."""
    try:
        address = ipaddress.ip_address(ip or "")
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    bits = 24 if address.version == 4 else 48
    return str(ipaddress.ip_network(f"{address}/{bits}", strict=False))


def _hmac(value: str, key: str, label: bytes) -> str:
    """용도(label)별 하위 키로 해시해 IP 해시와 이메일 해시를 서로 맞춰 볼 수 없게 한다."""
    subkey = hmac.new(key.encode(), label, hashlib.sha256).digest()
    return hmac.new(subkey, value.encode(), hashlib.sha256).hexdigest()[:HASH_CHARS]


def ip_hash(ip: str | None, key: str) -> str | None:
    """키 없는 해시는 IPv4 전체를 해시해 되돌릴 수 있어 키가 비면 남기지 않는다."""
    return _hmac(ip, key, IP_HASH_LABEL) if ip and key else None


def _mask(email: str) -> str:
    """`abcd@gmail.com` → `ab***@gmail.com`. 로컬부가 2자 이하면 첫 1자만(관리자 화면 가림과 같은 규칙)."""
    local, at, domain = email.rpartition("@")
    if not at or not local:
        return "***"
    return f"{local[:2] if len(local) > 2 else local[:1]}***@{domain}"


def email_detail(email: str | None, key: str) -> dict[str, str | None] | None:
    """로그인 거절의 detail. 같은 사람의 반복을 세는 해시(소문자 기준)와 가린 값만."""
    if not email or not email.strip():
        return None
    email = email.strip()
    return {"email_hash": _hmac(email.lower(), key, EMAIL_HASH_LABEL) if key else None, "email_masked": _mask(email)}


def _ip_key() -> str:
    return get_settings().access_log_ip_key.get_secret_value()


def _scope_ip(scope: Scope) -> str | None:
    client = scope.get("client")
    return client_ip(Headers(scope=scope), client[0] if client else None)


def request_ip_hash(scope: Scope) -> str | None:
    """요청의 ip_hash. 관리자 감사 로그가 방문 로그와 같은 값을 쓴다."""
    return ip_hash(_scope_ip(scope), _ip_key())


def warn_missing_ip_key(settings: Settings) -> None:
    """키가 없어도 서버는 뜬다(자동 배포가 키보다 먼저 올 수 있다). ip_hash만 비운다."""
    if not settings.access_log_ip_key.get_secret_value():
        logger.warning("ACCESS_LOG_IP_KEY가 비어 있어 방문 로그·감사 로그에 ip_hash를 남기지 않는다")


# --- 기록 ---


def write_access_log(row: Mapping[str, Any]) -> None:
    """요청 트랜잭션과 따로 한 줄을 commit한다."""
    with get_session_factory().begin() as session:
        session.add(AccessLogOrm(**row))


def _skipped(scope: Scope) -> bool:
    """/health(30초마다), 토큰이 맞는 작업자 요청(폴링), CORS 사전 확인(비콘마다 한 줄이 더 생긴다)은 남기지 않는다."""
    path, headers = scope["path"], Headers(scope=scope)
    if path == "/health":
        return True
    if path.startswith(INTERNAL_PREFIX):
        return is_worker(headers, get_settings().worker_token.get_secret_value().encode())
    return scope["method"] == "OPTIONS" and "access-control-request-method" in headers


def _row(scope: Scope, state: dict, status_code: int, duration_ms: int) -> dict[str, Any]:
    headers = Headers(scope=scope)
    key = _ip_key()
    ip = _scope_ip(scope)
    route = scope.get("route")
    beacon = state.get(_BEACON)
    event = state.get(SECURITY_EVENT)
    return {
        "id": uuid4(),
        "at": datetime.now(UTC),
        "method": scope["method"][:10],
        "path": (beacon["path"] if beacon else scope["path"])[:MAX_PATH],
        "route": getattr(route, "path", None),
        "status": status_code,
        "duration_ms": duration_ms,
        "ip_hash": ip_hash(ip, key),
        "ip_prefix": ip_prefix(ip),
        "country": headers.get("cf-ipcountry", "")[:8] or None,
        "ua": headers.get("user-agent", "")[:MAX_UA] or None,
        "user_id": state.get(SESSION_USER_ID),
        "event": event,
        "detail": email_detail(state.get(SECURITY_EMAIL), key) if event else None,
        "referrer_host": beacon["referrer_host"] if beacon else None,
        "source": "beacon" if beacon else "api",
    }


class AccessLogMiddleware:
    """가장 바깥에 두어 최종 응답 상태(413·500 포함)를 본다."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _skipped(scope):
            return await self.app(scope, receive, send)
        state = scope.setdefault("state", {})  # 라우트의 request.state와 같은 dict
        started = time.perf_counter()
        status_code = 500

        async def tracked_send(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        finally:
            if not state.get(_SKIP):
                try:
                    row = _row(scope, state, status_code, int((time.perf_counter() - started) * 1000))
                    await run_in_threadpool(write_access_log, row)
                except Exception:
                    logger.warning("방문 로그를 남기지 못했다: %s %s", scope["method"], scope["path"], exc_info=True)


# --- 화면 비콘(POST /api/v1/beacon) ---


class BeaconRequest(BaseModel):
    path: str = Field(min_length=1, max_length=256, pattern=r"^/")
    referrer_host: str | None = Field(default=None, max_length=255)


async def _beacon_body_limit(request: Request) -> None:
    if len(await request.body()) > BEACON_MAX_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, f"요청 본문은 {BEACON_MAX_BYTES}바이트 이하")


beacon_router = APIRouter(tags=["beacon"])


@beacon_router.post(
    "/api/v1/beacon", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_beacon_body_limit)],
    responses={413: {"description": "본문 1KB 초과"}, 422: {"description": "path는 /로 시작하는 256자 이하"}},
)
def beacon(req: BeaconRequest, request: Request, db: SessionDep) -> Response:
    """화면 방문 한 번. 로그인이 필요 없고 쿠키를 만들지 않는다. 같은 IP에서 분당 60회를 넘으면 저장하지 않는다(응답은 같다)."""
    ip = _scope_ip(request.scope)
    hashed = ip_hash(ip, _ip_key())
    # 키가 없으면 ip_hash가 비어 대역(ip_prefix)으로 센다
    column, value = (AccessLogOrm.ip_hash, hashed) if hashed else (AccessLogOrm.ip_prefix, ip_prefix(ip))
    if value is not None:
        recent = db.scalar(select(func.count()).select_from(AccessLogOrm).where(
            AccessLogOrm.source == "beacon", column == value,
            AccessLogOrm.at > datetime.now(UTC) - timedelta(minutes=1),
        )) or 0
        if recent >= BEACON_PER_MINUTE:
            setattr(request.state, _SKIP, True)
            return Response(status_code=status.HTTP_204_NO_CONTENT)
    setattr(request.state, _BEACON, {"path": req.path, "referrer_host": req.referrer_host})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def install_access_log(app: FastAPI, settings: Settings) -> None:
    """install_http 뒤에 불러 가장 바깥 미들웨어로 둔다."""
    warn_missing_ip_key(settings)
    app.include_router(beacon_router)
    app.add_middleware(AccessLogMiddleware)
