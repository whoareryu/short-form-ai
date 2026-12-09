"""프로젝트 API 라우터."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from apps.editing.adapter.inbound.api.schemas.error_schemas import ErrorResponse, ValidationErrorResponse
from apps.editing.adapter.inbound.api.schemas.project_schemas import (
    ConfirmTranscriptRequest,
    CreatedProjectResponse,
    CreateProjectRequest,
    EditHookTitleRequest,
    ProjectResponse,
    SelectProtagonistRequest,
    ShortsResponse,
    TranscriptResponse,
)
from apps.editing.adapter.inbound.mappers import project_mappers as m
from apps.editing.app.ports.input.project_use_cases import (
    CompleteUpload,
    ConfirmTranscript,
    CreateProject,
    EditHookTitle,
    GetProject,
    GetTranscript,
    IssueUploadUrl,
    ListShorts,
    RetryProject,
    SelectProtagonist,
)
from apps.editing.dependencies.editing_dependencies import (
    CurrentUserIdDep,
    get_complete_upload,
    get_confirm_transcript,
    get_create_project,
    get_edit_hook_title,
    get_get_project,
    get_get_transcript,
    get_issue_upload_url,
    get_list_shorts,
    get_retry_project,
    get_select_protagonist,
)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])

_ERROR_DESCRIPTIONS = {
    401: "로그인 필요",
    404: "프로젝트 없음",
    409: "현재 상태에서 할 수 없는 요청",
    422: "요청 검증 실패",
    429: "재시도 횟수를 모두 씀",
    503: "저장소 일시 장애",
}


def _errors(*codes: int) -> dict:
    """라우트가 실제로 내는 오류 응답. 본문은 모두 {error, detail}이다."""
    return {
        code: {"model": ValidationErrorResponse if code == 422 else ErrorResponse,
               "description": _ERROR_DESCRIPTIONS[code]}
        for code in (401, *codes)
    }


@router.post("", status_code=status.HTTP_201_CREATED, responses=_errors(422, 503))
def create_project(
    req: CreateProjectRequest,
    user_id: CurrentUserIdDep,
    use_case: Annotated[CreateProject, Depends(get_create_project)],
) -> CreatedProjectResponse:
    return m.to_created_response(use_case.execute(m.to_create_command(req, user_id)))


@router.post("/{project_id}/upload-url", responses=_errors(404, 409, 422, 503))
def issue_upload_url(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[IssueUploadUrl, Depends(get_issue_upload_url)]
) -> CreatedProjectResponse:
    return m.to_created_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/upload-complete", responses=_errors(404, 409, 422, 503))
def complete_upload(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[CompleteUpload, Depends(get_complete_upload)]
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(project_id, user_id))


@router.get("/{project_id}", responses=_errors(404, 422, 503))
def get_project(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[GetProject, Depends(get_get_project)]
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/protagonist", responses=_errors(404, 409, 422, 503))
def select_protagonist(
    project_id: UUID, user_id: CurrentUserIdDep,
    req: SelectProtagonistRequest,
    use_case: Annotated[SelectProtagonist, Depends(get_select_protagonist)],
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(m.to_select_command(project_id, user_id, req)))


@router.get("/{project_id}/transcript", responses=_errors(404, 422))
def get_transcript(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[GetTranscript, Depends(get_get_transcript)]
) -> TranscriptResponse:
    return m.to_transcript_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/transcript/confirm", responses=_errors(404, 409, 422, 503))
def confirm_transcript(
    project_id: UUID, user_id: CurrentUserIdDep,
    req: ConfirmTranscriptRequest,
    use_case: Annotated[ConfirmTranscript, Depends(get_confirm_transcript)],
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(m.to_confirm_command(project_id, user_id, req)))


@router.get("/{project_id}/shorts", responses=_errors(404, 422, 503))
def list_shorts(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[ListShorts, Depends(get_list_shorts)]
) -> ShortsResponse:
    return m.to_shorts_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/shorts/{short_id}/hook-title", responses=_errors(404, 409, 422, 503))
def edit_hook_title(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    req: EditHookTitleRequest,
    use_case: Annotated[EditHookTitle, Depends(get_edit_hook_title)],
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(m.to_hook_title_command(project_id, short_id, user_id, req)))


@router.post("/{project_id}/retry", responses=_errors(404, 409, 422, 429, 503))
def retry_project(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[RetryProject, Depends(get_retry_project)]
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(project_id, user_id))
