"""프로젝트 유스케이스 입출력."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from apps.editing.app.dtos.feedback_dtos import ShortFeedbackDto
from apps.editing.app.dtos.post import PostDto
from apps.editing.domain.value_objects.statuses import SubtitleStyle


class CreateProjectCommand(BaseModel):
    owner_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    training_consent: bool = False  # AI 개선 동의(선택). 기본 꺼짐
    prompt: str | None = None  # 숏폼 지시 문장(선택)


class SetTrainingConsentCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    consent: bool


class PhotoInput(BaseModel):
    filename: str
    content_type: str
    size_bytes: int


class CreatePhotoProjectCommand(BaseModel):
    owner_id: UUID
    prompt: str
    photos: list[PhotoInput]


class CreateTravelProjectCommand(CreatePhotoProjectCommand):
    """여행일지. prompt는 사용자 메모다."""

    show_place: bool = True
    blur_enabled: bool = True


class CreateDiaryProjectCommand(BaseModel):
    """여행일지 영상(style "travel")·브이로그(style "vlog"). items는 사진과 클립을 올리는 순서대로.
    show_place가 None이면 도메인이 style로 기본값을 정한다."""

    owner_id: UUID
    style: str
    prompt: str
    items: list[PhotoInput]
    show_place: bool | None = None
    blur_enabled: bool = True


class IssueInputUploadUrlsCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    names: list[str]  # inputs/{n}.{ext}


class TrackDto(BaseModel):
    track_id: str
    thumbnail_url: str | None  # 또렷한 얼굴이 없는 트랙은 None


class PersonMemberDto(BaseModel):
    person_id: str
    thumbnail_url: str
    tracks: list[TrackDto]  # 지금 트랙(나눠 간 트랙 제외). 트랙 목록이 없는 예전 결과는 빈 목록
    split_from: str | None  # 사용자가 나눠 만든 인물이면 떼어 낸 인물 id


class PersonDto(BaseModel):
    person_id: str
    thumbnail_url: str
    members: list[PersonMemberDto]  # 묶음의 원래 인물(대표 포함, 목록 순서). 합치지 않은 인물은 자기 자신만


class PromptNoteDto(BaseModel):
    status: str  # followed | partial | unmet
    note: str


class ProjectDto(BaseModel):
    id: UUID
    kind: str
    prompt: str | None  # 사진 프로젝트의 프롬프트, 여행일지의 메모, 영상 프로젝트의 숏폼 지시 문장
    prompt_note: PromptNoteDto | None  # plan이 지시 문장을 얼마나 따랐는지. 없으면 None
    show_place: bool  # 여행일지에서 도시 이름을 쓸지. 다른 종류는 False
    filename: str
    content_type: str
    size_bytes: int
    status: str
    media_kind: str | None
    persons: list[PersonDto]
    protagonist_person_ids: list[str]
    blur_enabled: bool
    reframe_enabled: bool
    failure_code: str | None
    failed_stage: str | None
    failure_reason: str | None
    retries_left: int
    rerender_failed_at: datetime | None  # 훅 제목 고침(재렌더)이 실패한 시각. 결과는 예전 그대로다
    source_url: str | None
    training_consent: bool
    training_consent_at: datetime | None  # 마지막으로 동의한 시각. 동의한 적이 없으면 None
    training_consent_withdrawn_at: datetime | None  # 철회한 시각. 동의 중이거나 철회한 적이 없으면 None
    created_at: datetime
    updated_at: datetime


class CreatedProjectDto(BaseModel):
    project: ProjectDto
    upload_url: str
    upload_headers: dict[str, str]


class PhotoUploadDto(BaseModel):
    name: str  # inputs/{n}.{ext}
    upload_url: str
    upload_headers: dict[str, str]


class CreatedPhotoProjectDto(BaseModel):
    project: ProjectDto
    uploads: list[PhotoUploadDto]  # 사진 순서대로


class InputUploadUrlsDto(BaseModel):
    uploads: list[PhotoUploadDto]  # 요청한 이름 순서대로


class SelectProtagonistCommand(BaseModel):
    """person_ids를 여러 개 고르면 같은 인물로 합친다. 빈 목록이면 주인공 없음."""

    project_id: UUID
    owner_id: UUID
    person_ids: list[str]
    blur_enabled: bool
    reframe_enabled: bool = True


class MergePersonsCommand(BaseModel):
    """인물 선택 단계에서 잘못 갈린 인물(2명 이상)을 한 인물로 합친다."""

    project_id: UUID
    owner_id: UUID
    person_ids: list[str]


class SplitPersonCommand(BaseModel):
    """인물 선택 단계에서 한 인물로 잘못 묶인 트랙들을 떼어 새 인물로 만든다."""

    project_id: UUID
    owner_id: UUID
    track_ids: list[str]


class TranscriptSegmentDto(BaseModel):
    segment_id: str
    start: float
    end: float
    text: str


class SegmentEdit(BaseModel):
    """text가 빈 문자열이면 세그먼트는 남기고 자막 텍스트만 비운다."""

    segment_id: str
    text: str


class EndCardInput(BaseModel):
    """마지막 안내 화면 입력. 정리·검사는 도메인 EndCard가 한다."""

    channel_name: str | None = None
    video_url: str | None = None


class ConfirmTranscriptCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    edits: list[SegmentEdit]
    end_card: EndCardInput | None = None


class CutDto(BaseModel):
    """원본 기준 초. 시간순이고 겹치지 않는다."""

    start: float
    end: float


class ShortDto(BaseModel):
    short_id: str
    index: int
    title: str
    style: str
    start: float
    end: float
    hook_title: str | None  # EDL의 훅 제목
    cuts: list[CutDto]  # EDL의 컷. EDL에 없으면 빈 목록
    download_url: str | None
    feedback: ShortFeedbackDto | None = None  # 내 평가. 없으면 None
    post: PostDto | None = None  # 함께 내는 글. 없으면 None


class EditHookTitleCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    short_id: str
    hook_title: str


class EditPostCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    short_id: str
    post: PostDto


class EditSubtitleStyleCommand(BaseModel):
    project_id: UUID
    owner_id: UUID
    short_id: str
    style: SubtitleStyle


class ProjectSummaryDto(BaseModel):
    """목록 화면용 최소 필드."""

    id: UUID
    kind: str
    filename: str
    status: str
    failure_code: str | None
    shorts_count: int  # 결과 영상이 있는 숏폼 수(다시 만드는 중에도 예전 영상은 센다)
    created_at: datetime
    updated_at: datetime


class ProjectPageDto(BaseModel):
    items: list[ProjectSummaryDto]
    next_offset: int | None  # 다음 쪽이 없으면 None
