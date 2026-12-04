from fastapi import FastAPI

from apps.editing.adapter.inbound.api.v1 import internal_jobs_router, projects_router
from apps.editing.adapter.inbound.api.v1.error_handlers import register_error_handlers
from apps.identity.adapter.inbound.api.v1 import auth_router
from apps.identity.adapter.inbound.api.v1.error_handlers import register_error_handlers as register_identity_errors
from core.matrix.grid_keymaker_secret_manager import Settings, get_settings
from core.matrix.grid_sentinel_http_manager import install_http


def create_app(settings: Settings) -> FastAPI:
    docs = settings.expose_docs
    app = FastAPI(
        title=settings.app_name,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    install_http(app, settings)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # BC 라우터는 여기에 등록한다: app.include_router(...)
    app.include_router(projects_router.router)
    app.include_router(internal_jobs_router.router)
    app.include_router(auth_router.router)
    register_error_handlers(app)
    register_identity_errors(app)
    return app


app = create_app(get_settings())
