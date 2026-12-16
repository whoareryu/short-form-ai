"""관리자 API 호출과 거절을 감사 로그에 남기는 미들웨어.

관리자 판정(core `current_admin_id`)이 request.state에 남긴 사용자와 거절 여부를 읽고, 응답 상태를 더해 기록한다.
판정 전에 끝난 요청(로그인 안 함 401, 허용 목록 403)은 사용자가 없어 남기지 않는다.
"""

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from apps.admin.adapter.inbound.api.v1.admin_router import ADMIN_PREFIX, REVEAL_REASON, REVEAL_TARGET
from apps.admin.app.dtos.admin_dtos import AdminCall
from apps.admin.dependencies.admin_dependencies import (
    ADMIN_ACTOR_ID,
    ADMIN_DENIED,
    record_admin_call,
    request_ip_hash,
)


class AdminAuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope["path"] if scope["type"] == "http" else ""
        if not (path == ADMIN_PREFIX or path.startswith(ADMIN_PREFIX + "/")):
            return await self.app(scope, receive, send)
        state = scope.setdefault("state", {})  # 라우트의 request.state와 같은 dict
        recorded = False

        async def record(status: int) -> None:
            nonlocal recorded
            recorded = True
            if (actor := state.get(ADMIN_ACTOR_ID)) is not None:
                call = AdminCall(
                    actor_user_id=actor, denied=state.get(ADMIN_DENIED, True), path=path, status=status,
                    reveal_target=state.get(REVEAL_TARGET), reason=state.get(REVEAL_REASON),
                    ip_hash=request_ip_hash(scope),
                )
                await run_in_threadpool(record_admin_call, call)

        async def audited_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                await record(message["status"])  # 응답을 내보내기 전에 남긴다
            await send(message)

        try:
            await self.app(scope, receive, audited_send)
        except Exception:
            if not recorded:  # 처리되지 않은 오류는 바깥 CatchAll이 500으로 바꾼다
                await record(500)
            raise


def install_admin_audit(app: FastAPI) -> None:
    """core의 CatchAll 안쪽에 두려고 install_http보다 먼저 부른다(나중에 더한 미들웨어가 바깥쪽)."""
    app.add_middleware(AdminAuditMiddleware)
