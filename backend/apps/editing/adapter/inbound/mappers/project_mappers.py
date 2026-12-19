"""프로젝트 schema ↔ dto 변환."""

from uuid import UUID

from apps.editing.adapter.inbound.api.schemas.project_schemas import (
    ConfirmTranscriptRequest,
    CreatedPhotoProjectResponse,
    CreatedProjectResponse,
    CreateDiaryProjectRequest,
    CreatePhotoProjectRequest,
    CreateProjectRequest,
    CreateTravelProjectRequest,
    EditHookTitleRequest,
    EditPostRequest,
    EditSubtitleStyleRequest,
    InputUploadUrlsRequest,
    InputUploadUrlsResponse,
    MergePersonsRequest,
    ProjectListResponse,
    ProjectResponse,
    SelectProtagonistRequest,
    SetTrainingConsentRequest,
    SplitPersonRequest,
    ShortFeedbackResponse,
    ShortResponse,
    ShortsResponse,
    SubmitShortFeedbackRequest,
    TranscriptResponse,
    TranscriptSegmentResponse,
)
from apps.editing.app.dtos.feedback_dtos import ShortFeedbackDto, SubmitShortFeedbackCommand
from apps.editing.app.dtos.project_dtos import (
    ConfirmTranscriptCommand,
    CreatedPhotoProjectDto,
    CreatedProjectDto,
    CreateDiaryProjectCommand,
    CreatePhotoProjectCommand,
    CreateProjectCommand,
    CreateTravelProjectCommand,
    EditHookTitleCommand,
    EditPostCommand,
    EditSubtitleStyleCommand,
    InputUploadUrlsDto,
    IssueInputUploadUrlsCommand,
    MergePersonsCommand,
    EndCardInput,
    PhotoInput,
    ProjectDto,
    ProjectPageDto,
    SegmentEdit,
    SelectProtagonistCommand,
    SetTrainingConsentCommand,
    SplitPersonCommand,
    ShortDto,
    TranscriptSegmentDto,
)


def to_create_command(req: CreateProjectRequest, owner_id: UUID) -> CreateProjectCommand:
    return CreateProjectCommand(owner_id=owner_id, filename=req.filename, content_type=req.content_type,
                                size_bytes=req.size_bytes, training_consent=req.training_consent,
                                prompt=req.prompt)


def to_consent_command(project_id: UUID, owner_id: UUID, req: SetTrainingConsentRequest) -> SetTrainingConsentCommand:
    return SetTrainingConsentCommand(project_id=project_id, owner_id=owner_id, consent=req.consent)


def to_create_photo_command(req: CreatePhotoProjectRequest, owner_id: UUID) -> CreatePhotoProjectCommand:
    photos = [PhotoInput(**p.model_dump()) for p in req.photos]
    return CreatePhotoProjectCommand(owner_id=owner_id, prompt=req.prompt, photos=photos)


def to_create_travel_command(req: CreateTravelProjectRequest, owner_id: UUID) -> CreateTravelProjectCommand:
    photos = [PhotoInput(**p.model_dump()) for p in req.photos]
    return CreateTravelProjectCommand(owner_id=owner_id, prompt=req.prompt, photos=photos,
                                      show_place=req.show_place, blur_enabled=req.blur)


def to_create_diary_command(req: CreateDiaryProjectRequest, owner_id: UUID) -> CreateDiaryProjectCommand:
    items = [PhotoInput(**p.model_dump()) for p in req.items]
    return CreateDiaryProjectCommand(owner_id=owner_id, style=req.style, prompt=req.prompt, items=items,
                                     show_place=req.show_place, blur_enabled=req.blur)


def to_input_upload_urls_command(project_id: UUID, owner_id: UUID,
                                 req: InputUploadUrlsRequest) -> IssueInputUploadUrlsCommand:
    return IssueInputUploadUrlsCommand(project_id=project_id, owner_id=owner_id, names=req.names)


def to_input_upload_urls_response(dto: InputUploadUrlsDto) -> InputUploadUrlsResponse:
    return InputUploadUrlsResponse.model_validate(dto.model_dump())


def to_merge_command(project_id: UUID, owner_id: UUID, req: MergePersonsRequest) -> MergePersonsCommand:
    return MergePersonsCommand(project_id=project_id, owner_id=owner_id, person_ids=req.person_ids)


def to_split_command(project_id: UUID, owner_id: UUID, req: SplitPersonRequest) -> SplitPersonCommand:
    return SplitPersonCommand(project_id=project_id, owner_id=owner_id, track_ids=req.track_ids)


def to_select_command(project_id: UUID, owner_id: UUID, req: SelectProtagonistRequest) -> SelectProtagonistCommand:
    return SelectProtagonistCommand(project_id=project_id, owner_id=owner_id, person_ids=req.person_ids,
                                    blur_enabled=req.blur_enabled, reframe_enabled=req.reframe_enabled)


def to_confirm_command(project_id: UUID, owner_id: UUID, req: ConfirmTranscriptRequest) -> ConfirmTranscriptCommand:
    edits = [SegmentEdit(segment_id=e.segment_id, text=e.text) for e in req.edits]
    end_card = EndCardInput(**req.end_card.model_dump()) if req.end_card else None
    return ConfirmTranscriptCommand(project_id=project_id, owner_id=owner_id, edits=edits, end_card=end_card)


def to_post_command(project_id: UUID, short_id: str, owner_id: UUID, req: EditPostRequest) -> EditPostCommand:
    return EditPostCommand(project_id=project_id, owner_id=owner_id, short_id=short_id, post=req)


def to_hook_title_command(project_id: UUID, short_id: str, owner_id: UUID,
                          req: EditHookTitleRequest) -> EditHookTitleCommand:
    return EditHookTitleCommand(project_id=project_id, owner_id=owner_id, short_id=short_id,
                                hook_title=req.hook_title)


def to_style_command(project_id: UUID, short_id: str, owner_id: UUID,
                     req: EditSubtitleStyleRequest) -> EditSubtitleStyleCommand:
    return EditSubtitleStyleCommand(project_id=project_id, owner_id=owner_id, short_id=short_id, style=req.style)


def to_feedback_command(project_id: UUID, short_id: str, owner_id: UUID,
                        req: SubmitShortFeedbackRequest) -> SubmitShortFeedbackCommand:
    return SubmitShortFeedbackCommand(project_id=project_id, owner_id=owner_id, short_id=short_id,
                                      rating=req.rating, reasons=req.reasons, note=req.note)


def to_feedback_response(dto: ShortFeedbackDto) -> ShortFeedbackResponse:
    return ShortFeedbackResponse.model_validate(dto.model_dump())


def to_project_response(dto: ProjectDto) -> ProjectResponse:
    return ProjectResponse.model_validate(dto.model_dump())


def to_project_list_response(dto: ProjectPageDto) -> ProjectListResponse:
    return ProjectListResponse.model_validate({"projects": [i.model_dump() for i in dto.items],
                                               "next_offset": dto.next_offset})


def to_created_response(dto: CreatedProjectDto) -> CreatedProjectResponse:
    return CreatedProjectResponse.model_validate(dto.model_dump())


def to_created_photo_response(dto: CreatedPhotoProjectDto) -> CreatedPhotoProjectResponse:
    return CreatedPhotoProjectResponse.model_validate(dto.model_dump())


def to_transcript_response(dtos: list[TranscriptSegmentDto]) -> TranscriptResponse:
    return TranscriptResponse(segments=[TranscriptSegmentResponse.model_validate(d.model_dump()) for d in dtos])


def to_shorts_response(dtos: list[ShortDto]) -> ShortsResponse:
    return ShortsResponse(shorts=[ShortResponse.model_validate(d.model_dump()) for d in dtos])
