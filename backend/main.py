from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.editing.adapter.inbound.api.v1 import internal_jobs_router, projects_router
from apps.editing.adapter.inbound.api.v1.error_handlers import register_error_handlers
from core.matrix.grid_keymaker_secret_manager import get_settings

settings = get_settings()

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_base_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# BC 라우터는 여기에 등록한다: app.include_router(...)
app.include_router(projects_router.router)
app.include_router(internal_jobs_router.router)
register_error_handlers(app)
