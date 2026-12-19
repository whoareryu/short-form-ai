"""프로젝트 API 라우터."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from apps.editing.adapter.inbound.api.schemas.error_schemas import ErrorResponse, ValidationErrorResponse
from apps.editing.adapter.inbound.api.schemas.multipart_upload_schemas import (
    AbortMultipartRequest,
    CompleteMultipartRequest,
    MultipartUploadResponse,
    PartUrlsResponse,
    SignPartsRequest,
)
from apps.editing.adapter.inbound.api.schemas.project_schemas import (
    ConfirmTranscriptRequest,
    CreatedPhotoProjectResponse,
    CreatedProjectResponse,
    CreateDiaryProjectRequest,
    CreatePhotoProjectRequest,
    CreateTravelProjectRequest,
    CreateProjectRequest,
    EditHookTitleRequest,
    EditPostRequest,
    EditSubtitleStyleRequest,
    InputUploadUrlsRequest,
    InputUploadUrlsResponse,
    MergePersonsRequest,
    PostResponse,
    ProjectListResponse,
    ProjectResponse,
    SelectProtagonistRequest,
    SetTrainingConsentRequest,
    SplitPersonRequest,
    ShortFeedbackResponse,
    ShortsResponse,
    SubmitShortFeedbackRequest,
    TranscriptResponse,
)
from apps.editing.adapter.inbound.mappers import multipart_upload_mappers as mm
from apps.editing.adapter.inbound.mappers import project_mappers as m
from apps.editing.app.ports.input.feedback_use_cases import (
    DeleteShortFeedback,
    RecordShortDownload,
    SubmitShortFeedback,
)
from apps.editing.app.ports.input.multipart_upload_use_cases import (
    AbortMultipartUpload,
    CompleteMultipartUpload,
    SignUploadParts,
    StartMultipartUpload,
)
from apps.editing.app.ports.input.project_use_cases import (
    CompleteUpload,
    ConfirmTranscript,
    CreateDiaryProject,
    CreatePhotoProject,
    CreateTravelProject,
    CreateProject,
    EditHookTitle,
    EditPost,
    EditSubtitleStyle,
    GetProject,
    GetTranscript,
    IssueInputUploadUrls,
    IssueUploadUrl,
    ListProjects,
    ListShorts,
    MergePersons,
    ResetPersons,
    RetryProject,
    SelectProtagonist,
    SetTrainingConsent,
    SplitPerson,
)
from apps.editing.dependencies.editing_dependencies import (
    CurrentUserIdDep,
    get_abort_multipart_upload,
    get_complete_multipart_upload,
    get_complete_upload,
    get_confirm_transcript,
    get_create_diary_project,
    get_create_photo_project,
    get_create_travel_project,
    get_create_project,
    get_delete_short_feedback,
    get_edit_hook_title,
    get_edit_post,
    get_edit_subtitle_style,
    get_get_project,
    get_get_transcript,
    get_issue_input_upload_urls,
    get_issue_upload_url,
    get_list_projects,
    get_list_shorts,
    get_merge_persons,
    get_reset_persons,
    get_record_short_download,
    get_retry_project,
    get_select_protagonist,
    get_set_training_consent,
    get_sign_upload_parts,
    get_start_multipart_upload,
    get_split_person,
    get_submit_short_feedback,
)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])

_ERROR_DESCRIPTIONS = {
    401: "로그인 필요",
    404: "프로젝트 없음",
    409: "현재 상태에서 할 수 없는 요청",
    422: "요청 검증 실패",
    429: "횟수 제한: 재시도를 모두 씀(RetryLimitExceeded), 진행 중 프로젝트가 많음(TooManyActiveProjects), 하루 생성 수를 다 씀(DailyProjectLimitReached), 서비스 전체가 붐빔(ServiceBusy)",
    503: "저장소 일시 장애",
}


def _errors(*codes: int) -> dict:
    """라우트가 실제로 내는 오류 응답. 본문은 모두 {error, detail}이다."""
    return {
        code: {"model": ValidationErrorResponse if code == 422 else ErrorResponse,
               "description": _ERROR_DESCRIPTIONS[code]}
        for code in (401, *codes)
    }


@router.post("", status_code=status.HTTP_201_CREATED, responses=_errors(422, 429, 503))
def create_project(
    req: CreateProjectRequest,
    user_id: CurrentUserIdDep,
    use_case: Annotated[CreateProject, Depends(get_create_project)],
) -> CreatedProjectResponse:
    return m.to_created_response(use_case.execute(m.to_create_command(req, user_id)))


@router.post("/photo", status_code=status.HTTP_201_CREATED, responses=_errors(422, 429, 503))
def create_photo_project(
    req: CreatePhotoProjectRequest,
    user_id: CurrentUserIdDep,
    use_case: Annotated[CreatePhotoProject, Depends(get_create_photo_project)],
) -> CreatedPhotoProjectResponse:
    """사진 1~5장과 프롬프트로 홍보 영상 프로젝트를 만든다. 사진마다 업로드 URL을 준다."""
    return m.to_created_photo_response(use_case.execute(m.to_create_photo_command(req, user_id)))


@router.post("/travel", status_code=status.HTTP_201_CREATED, responses=_errors(422, 429, 503))
def create_travel_project(
    req: CreateTravelProjectRequest,
    user_id: CurrentUserIdDep,
    use_case: Annotated[CreateTravelProject, Depends(get_create_travel_project)],
) -> CreatedPhotoProjectResponse:
    """사진 3~20장과 메모로 여행일지 영상 프로젝트를 만든다. 사진마다 업로드 URL을 준다."""
    return m.to_created_photo_response(use_case.execute(m.to_create_travel_command(req, user_id)))


@router.post("/diary", status_code=status.HTTP_201_CREATED, responses=_errors(422, 429, 503))
def create_diary_project(
    req: CreateDiaryProjectRequest,
    user_id: CurrentUserIdDep,
    use_case: Annotated[CreateDiaryProject, Depends(get_create_diary_project)],
) -> CreatedPhotoProjectResponse:
    """사진·영상 클립 3~20개(클립 1개 이상)와 메모로 여행일지 영상·브이로그 프로젝트를 만든다. 입력마다 업로드 URL을 준다."""
    return m.to_created_photo_response(use_case.execute(m.to_create_diary_command(req, user_id)))


@router.get("", responses=_errors(422))
def list_projects(
    user_id: CurrentUserIdDep,
    use_case: Annotated[ListProjects, Depends(get_list_projects)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,  # 너무 큰 값이 DB 정수 범위를 넘지 않게
) -> ProjectListResponse:
    """로그인 사용자의 프로젝트 목록. 최근 만든 순, limit/offset 쪽 나눔."""
    return m.to_project_list_response(use_case.execute(user_id, limit=limit, offset=offset))


@router.post("/{project_id}/upload-url", responses=_errors(404, 409, 422, 503))
def issue_upload_url(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[IssueUploadUrl, Depends(get_issue_upload_url)]
) -> CreatedProjectResponse:
    return m.to_created_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/input-upload-urls", responses=_errors(404, 409, 422, 503))
def issue_input_upload_urls(
    project_id: UUID, req: InputUploadUrlsRequest, user_id: CurrentUserIdDep,
    use_case: Annotated[IssueInputUploadUrls, Depends(get_issue_input_upload_urls)],
) -> InputUploadUrlsResponse:
    """업로드 전인 사진·여행일지·브이로그 프로젝트의 입력 일부에 새 업로드 URL을 준다(만료, 실패한 입력만 다시 올리기)."""
    return m.to_input_upload_urls_response(use_case.execute(m.to_input_upload_urls_command(project_id, user_id, req)))


@router.post("/{project_id}/upload-complete", responses=_errors(404, 409, 422, 429, 503))
def complete_upload(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[CompleteUpload, Depends(get_complete_upload)]
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/multipart-upload", responses=_errors(404, 409, 422, 503))
def start_multipart_upload(
    project_id: UUID, user_id: CurrentUserIdDep,
    use_case: Annotated[StartMultipartUpload, Depends(get_start_multipart_upload)],
) -> MultipartUploadResponse:
    """큰 원본 영상을 파트로 나눠 올린다. 파트마다 presigned PUT URL을 준다. 작은 파일은 upload_url 하나로 올린다."""
    return mm.to_multipart_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/multipart-upload/parts", responses=_errors(404, 409, 422, 503))
def sign_upload_parts(
    project_id: UUID, user_id: CurrentUserIdDep, req: SignPartsRequest,
    use_case: Annotated[SignUploadParts, Depends(get_sign_upload_parts)],
) -> PartUrlsResponse:
    """고른 파트의 URL을 다시 준다(만료됐거나 파트를 다시 올릴 때)."""
    return mm.to_part_urls_response(use_case.execute(project_id, user_id, req.upload_id, req.part_numbers))


@router.post("/{project_id}/multipart-upload/complete", responses=_errors(404, 409, 422, 429, 503))
def complete_multipart_upload(
    project_id: UUID, user_id: CurrentUserIdDep, req: CompleteMultipartRequest,
    use_case: Annotated[CompleteMultipartUpload, Depends(get_complete_multipart_upload)],
) -> ProjectResponse:
    """파트를 합치고 upload-complete와 같이 크기를 확인해 전처리를 시작한다. 다시 보내면 현재 상태를 준다."""
    return m.to_project_response(use_case.execute(mm.to_complete_multipart_command(project_id, user_id, req)))


@router.post("/{project_id}/multipart-upload/abort", status_code=status.HTTP_204_NO_CONTENT,
             responses=_errors(404, 409, 422, 503))
def abort_multipart_upload(
    project_id: UUID, user_id: CurrentUserIdDep, req: AbortMultipartRequest,
    use_case: Annotated[AbortMultipartUpload, Depends(get_abort_multipart_upload)],
) -> None:
    """올리던 파트를 버린다. 없는 업로드여도 204."""
    use_case.execute(project_id, user_id, req.upload_id)


@router.get("/{project_id}", responses=_errors(404, 422, 503))
def get_project(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[GetProject, Depends(get_get_project)]
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/persons/merge", responses=_errors(404, 409, 422, 503))
def merge_persons(
    project_id: UUID, user_id: CurrentUserIdDep,
    req: MergePersonsRequest,
    use_case: Annotated[MergePersons, Depends(get_merge_persons)],
) -> ProjectResponse:
    """주인공을 고르기 전(awaiting_protagonist)에 인물 2명 이상을 한 인물로 합친다. 대표는 목록 앞쪽 인물."""
    return m.to_project_response(use_case.execute(m.to_merge_command(project_id, user_id, req)))


@router.post("/{project_id}/persons/split", responses=_errors(404, 409, 422, 503))
def split_person(
    project_id: UUID, user_id: CurrentUserIdDep,
    req: SplitPersonRequest,
    use_case: Annotated[SplitPerson, Depends(get_split_person)],
) -> ProjectResponse:
    """주인공을 고르기 전(awaiting_protagonist)에 한 인물의 트랙 일부를 떼어 새 인물로 만든다.
    트랙 목록이 없는 예전 작업자 결과는 409 TracksUnavailable."""
    return m.to_project_response(use_case.execute(m.to_split_command(project_id, user_id, req)))


@router.post("/{project_id}/persons/reset", responses=_errors(404, 409, 422, 503))
def reset_persons(
    project_id: UUID, user_id: CurrentUserIdDep,
    use_case: Annotated[ResetPersons, Depends(get_reset_persons)],
) -> ProjectResponse:
    """합치고 나눈 인물을 전처리가 묶은 그대로 되돌린다(awaiting_protagonist에서만)."""
    return m.to_project_response(use_case.execute(project_id, user_id))


@router.post("/{project_id}/protagonist", responses=_errors(404, 409, 422, 429, 503))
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


@router.post("/{project_id}/transcript/confirm", responses=_errors(404, 409, 422, 429, 503))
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


@router.post("/{project_id}/shorts/{short_id}/hook-title", responses=_errors(404, 409, 422, 429, 503))
def edit_hook_title(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    req: EditHookTitleRequest,
    use_case: Annotated[EditHookTitle, Depends(get_edit_hook_title)],
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(m.to_hook_title_command(project_id, short_id, user_id, req)))


@router.put("/{project_id}/shorts/{short_id}/post", responses=_errors(404, 409, 422))
def edit_post(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    req: EditPostRequest,
    use_case: Annotated[EditPost, Depends(get_edit_post)],
) -> PostResponse:
    """숏폼 하나의 글을 통째로 바꾼다(결과 영상이 있을 때: done, 재렌더 중). 영상은 다시 만들지 않는다."""
    return use_case.execute(m.to_post_command(project_id, short_id, user_id, req))


@router.post("/{project_id}/shorts/{short_id}/style", responses=_errors(404, 409, 422, 429, 503))
def edit_subtitle_style(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    req: EditSubtitleStyleRequest,
    use_case: Annotated[EditSubtitleStyle, Depends(get_edit_subtitle_style)],
) -> ProjectResponse:
    """숏폼 하나의 자막 스타일을 바꾸고 그 숏폼만 다시 렌더한다(영상 프로젝트만, 사진 프로젝트는 409)."""
    return m.to_project_response(use_case.execute(m.to_style_command(project_id, short_id, user_id, req)))


@router.put("/{project_id}/shorts/{short_id}/feedback", responses=_errors(404, 409, 422))
def submit_short_feedback(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    req: SubmitShortFeedbackRequest,
    use_case: Annotated[SubmitShortFeedback, Depends(get_submit_short_feedback)],
) -> ShortFeedbackResponse:
    """숏폼 하나를 평가한다(결과 영상이 있을 때: done, 재렌더 중). 다시 보내면 덮어쓴다."""
    return m.to_feedback_response(use_case.execute(m.to_feedback_command(project_id, short_id, user_id, req)))


@router.delete("/{project_id}/shorts/{short_id}/feedback", status_code=status.HTTP_204_NO_CONTENT,
               responses=_errors(404, 422))
def delete_short_feedback(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    use_case: Annotated[DeleteShortFeedback, Depends(get_delete_short_feedback)],
) -> Response:
    """내 평가를 지운다. 없어도 204."""
    use_case.execute(project_id, short_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/shorts/{short_id}/download", status_code=status.HTTP_204_NO_CONTENT,
             responses=_errors(404, 409, 422))
def record_short_download(
    project_id: UUID, short_id: str, user_id: CurrentUserIdDep,
    use_case: Annotated[RecordShortDownload, Depends(get_record_short_download)],
) -> Response:
    """다운로드를 눌렀다고 기록한다(횟수, 처음·마지막 시각). 주소는 GET /shorts의 download_url을 쓴다."""
    use_case.execute(project_id, short_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{project_id}/training-consent", responses=_errors(404, 422, 503))
def set_training_consent(
    project_id: UUID, user_id: CurrentUserIdDep,
    req: SetTrainingConsentRequest,
    use_case: Annotated[SetTrainingConsent, Depends(get_set_training_consent)],
) -> ProjectResponse:
    """내 영상과 평가를 AI 개선(평가 세트·학습)에 쓰는 동의를 켜거나 끈다. 상태와 상관없이 언제든 된다."""
    return m.to_project_response(use_case.execute(m.to_consent_command(project_id, user_id, req)))


@router.post("/{project_id}/retry", responses=_errors(404, 409, 422, 429, 503))
def retry_project(
    project_id: UUID, user_id: CurrentUserIdDep, use_case: Annotated[RetryProject, Depends(get_retry_project)]
) -> ProjectResponse:
    return m.to_project_response(use_case.execute(project_id, user_id))
