"""도메인 오류 → HTTP 응답 변환."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from apps.editing.domain.errors import (
    DailyProjectLimitReached,
    EditingError,
    InvalidStateTransition,
    JobNotFound,
    LeaseLost,
    ProjectNotFound,
    RetryLimitExceeded,
    ServiceBusy,
    StorageUnavailable,
    TooManyActiveProjects,
    TracksUnavailable,
    UploadIncomplete,
)

_STATUS = {
    ProjectNotFound: status.HTTP_404_NOT_FOUND,
    JobNotFound: status.HTTP_404_NOT_FOUND,
    InvalidStateTransition: status.HTTP_409_CONFLICT,
    UploadIncomplete: status.HTTP_409_CONFLICT,
    LeaseLost: status.HTTP_409_CONFLICT,
    TracksUnavailable: status.HTTP_409_CONFLICT,
    RetryLimitExceeded: status.HTTP_429_TOO_MANY_REQUESTS,
    TooManyActiveProjects: status.HTTP_429_TOO_MANY_REQUESTS,
    DailyProjectLimitReached: status.HTTP_429_TOO_MANY_REQUESTS,
    ServiceBusy: status.HTTP_429_TOO_MANY_REQUESTS,
    StorageUnavailable: status.HTTP_503_SERVICE_UNAVAILABLE,
}


async def _handle_editing_error(request: Request, exc: Exception) -> JSONResponse:
    code = _STATUS.get(type(exc), status.HTTP_422_UNPROCESSABLE_CONTENT)
    return JSONResponse(status_code=code, content={"error": type(exc).__name__, "detail": str(exc)})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(EditingError, _handle_editing_error)
