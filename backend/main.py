from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI

from apps.admin.adapter.inbound.api.v1 import admin_router
from apps.admin.adapter.inbound.api.v1.admin_audit_middleware import install_admin_audit
from apps.editing.adapter.inbound.api.v1 import internal_jobs_router, projects_router
from apps.editing.adapter.inbound.api.v1.error_handlers import register_error_handlers
from apps.editing.app.ports.input.worker_use_cases import GetWorkerStatus
from apps.editing.dependencies.editing_dependencies import get_worker_status
from apps.identity.adapter.inbound.api.v1 import auth_router
from apps.identity.adapter.inbound.api.v1.error_handlers import register_error_handlers as register_identity_errors
from apps.instagram.adapter.inbound.api.v1 import webhook_router as instagram_webhook_router
from core.matrix.grid_keymaker_secret_manager import Settings, get_settings
from core.matrix.grid_operator_access_log_manager import install_access_log
from core.matrix.grid_sentinel_http_manager import install_http
from core.matrix.grid_smith_erasure_manager import ERASERS_STATE
from core.matrix.grid_zion_session_manager import warn_admins_outside_allowlist
from scripts.account_erasers import default_account_erasers


def create_app(settings: Settings) -> FastAPI:
    docs = settings.expose_docs
    app = FastAPI(
        title=settings.app_name,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    install_admin_audit(app)  # install_http보다 먼저: 오류 처리(CatchAll) 안쪽에서 응답 상태를 본다
    install_http(app, settings)
    install_access_log(app, settings)  # install_http 뒤: 가장 바깥에서 최종 응답 상태를 본다. 비콘 라우트도 등록한다
    warn_admins_outside_allowlist(settings)
    setattr(app.state, ERASERS_STATE, default_account_erasers())  # 탈퇴(DELETE /api/v1/auth/me)가 부른다

    @app.get("/health")
    def health(worker: Annotated[GetWorkerStatus, Depends(get_worker_status)]) -> dict[str, str | datetime | None]:
        """공개 상태 점검. 작업자가 마지막으로 작업을 받은 시각만 더한다(작업자 id 등은 내보내지 않는다)."""
        return {"status": "ok", "worker_last_claimed_at": worker.execute().last_claimed_at}

    # BC 라우터는 여기에 등록한다: app.include_router(...)
    app.include_router(projects_router.router)
    app.include_router(internal_jobs_router.router)
    app.include_router(auth_router.router)
    app.include_router(admin_router.router)
    app.include_router(instagram_webhook_router.router)
    register_error_handlers(app)
    register_identity_errors(app)
    return app


app = create_app(get_settings())
