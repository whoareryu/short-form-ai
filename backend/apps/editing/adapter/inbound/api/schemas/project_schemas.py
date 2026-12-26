"""프로젝트 API 요청·응답 형식."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from apps.editing.adapter.inbound.api.schemas.job_schemas import JobKindName
from apps.editing.app.dtos.post import PostDto
from apps.editing.app.dtos.text import Text

# 도메인 열거형과 같은 값. tests/pure/editing/test_schema_literals.py가 어긋남을 잡는다
ProjectStatusName = Literal[
    "awaiting_upload", "uploaded", "preprocessing", "awaiting_protagonist", "analyzing",
    "awaiting_transcript_review", "planning", "rendering", "done", "failed",
]
ProjectKindName = Literal["video", "photo", "travel", "travel_video", "vlog"]
MediaKindName = Literal["speech", "silent"]
SubtitleStyleName = Literal["full_subtitle", "highlight"]
FailureCodeName = Literal["job_failed", "lease_expired", "worker_unavailable", "source_too_long", "clips_too_long"]
FeedbackRatingName = Literal["good", "bad"]
PromptNoteStatusName = Literal["followed", "partial", "unmet"]
FeedbackReasonName = Literal["bad_cut", "bad_subtitle", "bad_blur", "bad_framing", "boring", "other"]
MAX_SEGMENT_EDITS = 5000
_FORBID = ConfigDict(extra="forbid")  # 공개 요청은 모르는 키를 422로 거부한다


class CreateProjectRequest(BaseModel):
    model_config = _FORBID

    filename: Text = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)
    training_consent: bool = False  # 내 영상과 평가를 AI 개선에 쓰는 데 동의(선택). 기본 꺼짐
    # 숏폼 지시 문장(선택). 앞뒤 공백을 떼고 비면 지시 없음이다
    prompt: Text | None = Field(default=None, max_length=500)


class SetTrainingConsentRequest(BaseModel):
    """AI 개선 동의를 켜거나 끈다(언제든)."""

    model_config = _FORBID

    consent: bool


class PhotoRequest(BaseModel):
    """형식(jpeg·png·webp)과 크기(장당 15MB) 검사는 도메인이 한다."""

    model_config = _FORBID

    filename: Text = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)


class CreatePhotoProjectRequest(BaseModel):
    """사진 1~5장과 프롬프트 1~500자."""

    model_config = _FORBID

    prompt: Text = Field(min_length=1, max_length=500)
    photos: list[PhotoRequest] = Field(min_length=1, max_length=5)


class CreateTravelProjectRequest(BaseModel):
    """여행일지: 사진 3~20장과 메모 1~500자. 위치는 사진에서 도시 이름만 뽑고 좌표는 받지도 두지도 않는다."""

    model_config = _FORBID

    prompt: Text = Field(min_length=1, max_length=500)
    photos: list[PhotoRequest] = Field(min_length=3, max_length=20)
    show_place: bool = True  # 글·영상에 도시 이름을 쓸지
    blur: bool = True  # 주인공 말고 얼굴·번호판 흐림


class CreateDiaryProjectRequest(BaseModel):
    """여행일지 영상(style travel)·브이로그(style vlog): 사진·클립 3~20개(클립 1개 이상)와 메모.
    메모는 여행일지 1~500자, 브이로그 0~500자(도메인이 본다). 형식·크기(클립 2GiB, 합계 4GiB)도 도메인이 본다.
    show_place를 생략하면 여행일지는 켜고 브이로그는 끈다. 좌표는 받지도 두지도 않는다."""

    model_config = _FORBID

    style: Literal["travel", "vlog"]
    prompt: Text = Field(max_length=500)
    items: list[PhotoRequest] = Field(min_length=3, max_length=20)
    show_place: bool | None = None
    blur: bool = True  # 주인공 말고 얼굴·번호판 흐림


class InputUploadUrlsRequest(BaseModel):
    """다시 받을 입력 이름(inputs/{n}.{ext})."""

    model_config = _FORBID

    names: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(min_length=1, max_length=20)


class TrackResponse(BaseModel):
    track_id: str
    thumbnail_url: str | None  # 또렷한 얼굴이 없는 트랙은 null(골라 나눌 수는 있지만 얼굴을 보여 줄 수 없다)


class PersonMemberResponse(BaseModel):
    person_id: str
    thumbnail_url: str
    tracks: list[TrackResponse]  # 지금 트랙(나눠 간 트랙 제외). 트랙 목록이 없는 예전 작업자 결과는 빈 목록이고 나눌 수 없다
    split_from: str | None  # 사용자가 나눠 만든 인물이면 떼어 낸 인물 id


class PersonResponse(BaseModel):
    person_id: str
    thumbnail_url: str
    members: list[PersonMemberResponse]  # 묶음의 원래 인물(대표 포함, 목록 순서). 합치지 않은 인물은 자기 자신만


class PromptNoteResponse(BaseModel):
    status: PromptNoteStatusName
    note: str  # 1~200자, 결과 화면에 그대로 보인다


class ProjectResponse(BaseModel):
    id: UUID
    kind: ProjectKindName
    prompt: str | None  # 사진 프로젝트의 프롬프트, 여행일지의 메모, 영상 프로젝트의 숏폼 지시 문장(없으면 null)
    prompt_note: PromptNoteResponse | None  # plan이 지시 문장을 얼마나 따랐는지. 지시가 없거나 옛 작업자면 null
    show_place: bool  # 여행일지에서 도시 이름을 쓸지. 다른 종류는 false
    filename: str
    content_type: str
    size_bytes: int
    status: ProjectStatusName
    media_kind: MediaKindName | None
    persons: list[PersonResponse]
    protagonist_person_ids: list[str]
    blur_enabled: bool
    reframe_enabled: bool  # 주인공 얼굴을 따라 꽉 차게 자르기
    failure_code: FailureCodeName | None
    failed_stage: JobKindName | None
    failure_reason: str | None
    retries_left: int  # 사용자가 더 할 수 있는 재시도 횟수. 0이면 다시 올려야 한다
    # 훅 제목 고침(재렌더)이 실패한 시각. status는 done이고 결과(영상·훅 제목)는 고치기 전 그대로다. 다시 고치면 null
    rerender_failed_at: datetime | None
    source_url: str | None  # 원본 영상 presigned GET. 업로드 전에는 null
    training_consent: bool  # 내 영상과 평가를 AI 개선(평가 세트·학습)에 쓰는 데 동의
    training_consent_at: datetime | None  # 마지막으로 동의한 시각. 동의한 적이 없으면 null(철회해도 남는다)
    training_consent_withdrawn_at: datetime | None  # 철회한 시각. 다시 동의하면 null
    created_at: datetime
    updated_at: datetime


class ProjectSummaryResponse(BaseModel):
    """목록 항목. 자세한 값은 GET /projects/{id}로 받는다."""

    id: UUID
    kind: ProjectKindName  # 상세 응답의 kind와 같다
    filename: str
    status: ProjectStatusName
    failure_code: FailureCodeName | None
    # 결과 영상이 있는 숏폼 수(GET /shorts에서 download_url이 있는 수). 렌더 전은 0, 훅 제목 재렌더 중에도 예전 영상을 센다
    shorts_count: int
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    projects: list[ProjectSummaryResponse]  # 최근 만든 순
    next_offset: int | None  # 다음 쪽의 offset. 없으면 null


class CreatedProjectResponse(BaseModel):
    project: ProjectResponse
    upload_url: str
    upload_headers: dict[str, str]


class PhotoUploadResponse(BaseModel):
    name: str  # 저장 이름 inputs/{n}.{ext}
    upload_url: str
    upload_headers: dict[str, str]


class CreatedPhotoProjectResponse(BaseModel):
    project: ProjectResponse
    uploads: list[PhotoUploadResponse]  # 요청한 사진 순서대로


class InputUploadUrlsResponse(BaseModel):
    uploads: list[PhotoUploadResponse]  # 요청한 이름 순서대로


class SelectProtagonistRequest(BaseModel):
    """여러 id를 고르면 같은 인물로 합친다. 빈 목록이면 주인공 없음."""

    model_config = _FORBID

    person_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=20)
    blur_enabled: bool = True
    reframe_enabled: bool = True


class SplitPersonRequest(BaseModel):
    """인물 선택 단계에서 한 인물로 잘못 묶인 트랙을 떼어 새 인물로 만든다. 트랙은 모두 한 인물(구성원)의 것이어야 한다."""

    model_config = _FORBID

    track_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(min_length=1, max_length=2000)


class MergePersonsRequest(BaseModel):
    """인물 선택 단계에서 같은 사람인데 갈린 인물을 한 인물로 합친다. 이미 합친 인물의 id는 그 묶음으로 본다."""

    model_config = _FORBID

    person_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(min_length=2, max_length=20)


class TranscriptSegmentResponse(BaseModel):
    segment_id: str
    start: float
    end: float
    text: str


class TranscriptResponse(BaseModel):
    segments: list[TranscriptSegmentResponse]


class SegmentEditRequest(BaseModel):
    model_config = _FORBID

    segment_id: str = Field(min_length=1, max_length=100)
    text: Text = Field(max_length=2000)


class EndCardRequest(BaseModel):
    """마지막 안내 화면. 앞뒤 공백 정리와 형식 검사(30자, http/https 200자)는 도메인 EndCard가 한다."""

    model_config = _FORBID

    channel_name: Text | None = Field(default=None, max_length=100)
    video_url: Text | None = Field(default=None, max_length=1000)


class ConfirmTranscriptRequest(BaseModel):
    model_config = _FORBID

    edits: list[SegmentEditRequest] = Field(default=[], max_length=MAX_SEGMENT_EDITS)
    end_card: EndCardRequest | None = None


class CutResponse(BaseModel):
    start: float
    end: float


class ShortFeedbackResponse(BaseModel):
    """내 평가."""

    rating: FeedbackRatingName
    reasons: list[FeedbackReasonName]  # 아쉬워요 이유. 좋아요면 []
    note: str | None
    updated_at: datetime


class ShortResponse(BaseModel):
    short_id: str
    index: int
    title: str
    style: SubtitleStyleName
    start: float
    end: float
    hook_title: str | None
    download_url: str | None
    cuts: list[CutResponse]  # 원본 기준 컷(시간순). 길이는 컷 길이의 합
    feedback: ShortFeedbackResponse | None  # 내 평가. 없으면 null
    post: PostDto | None  # 함께 내는 글. 없으면 null


class ShortsResponse(BaseModel):
    shorts: list[ShortResponse]


def _hook_title(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 40:
        raise ValueError("훅 제목은 앞뒤 공백을 뺀 1~40자여야 한다")
    return value


class EditHookTitleRequest(BaseModel):
    """앞뒤 공백을 뗀 뒤 1~40자."""

    model_config = _FORBID

    hook_title: Annotated[Text, Field(max_length=1000), AfterValidator(_hook_title)]


# 글 고치기 요청과 응답. 해시태그는 # 없이 쓴다. 규칙은 도메인 Post가 정하고 어기면 422
EditPostRequest = PostDto
PostResponse = PostDto


class EditSubtitleStyleRequest(BaseModel):
    """full_subtitle(조각마다 풀자막) 또는 highlight(말하는 낱말을 칠함, 자막에 word_times가 있을 때)."""

    model_config = _FORBID

    style: SubtitleStyleName


class SubmitShortFeedbackRequest(BaseModel):
    """좋아요(good) 또는 아쉬워요(bad). 이유는 아쉬워요일 때만 여러 개(중복 없이), 메모는 선택이고 앞뒤 공백을 뗀다."""

    model_config = _FORBID

    rating: FeedbackRatingName
    reasons: list[FeedbackReasonName] = Field(default=[], max_length=6)
    note: Text | None = Field(default=None, max_length=300)
