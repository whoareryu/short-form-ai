"""작업 종류별 결과 형식."""

import logging
from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError, WrapValidator, field_validator, model_validator

from apps.editing.app.dtos.edl import STRICT as _STRICT
from apps.editing.app.dtos.edl import Edl, Seconds
from apps.editing.app.dtos.post import OptionalWorkerPost
from apps.editing.app.dtos.storyboard import DiaryStoryboard, Storyboard, TravelStoryboard
from apps.editing.app.dtos.text import Text
from apps.editing.domain.errors import InvalidArtifactName, InvalidJobResult, InvalidValue
from apps.editing.domain.value_objects.artifact_name import validate_artifact_name
from apps.editing.domain.value_objects.prompt_note import MAX_NOTE, PromptNote, PromptNoteStatus
from apps.editing.domain.value_objects.statuses import SubtitleStyle

logger = logging.getLogger(__name__)
Id = Annotated[Text, Field(min_length=1, max_length=100)]
M = TypeVar("M", bound=BaseModel)
# 작업 하나의 claude 비용(USD). 선택 키라 옛 작업자는 보내지 않는다(None). 상한은 열 Numeric(10,4) 안의 넉넉한 값
LlmCostUsd = Annotated[float, Field(ge=0, le=1000, strict=True)]


def _artifact_name(name: str) -> str:
    try:
        return validate_artifact_name(name)
    except InvalidArtifactName as e:
        raise ValueError(str(e)) from e  # pydantic은 ValueError만 검증 오류로 모은다


class JobResult(BaseModel):
    """complete의 result 최상위. 모든 작업 종류가 선택 키 llm_cost_usd를 받는다(계약 4장)."""

    model_config = _STRICT
    llm_cost_usd: LlmCostUsd | None = None


# 인물 트랙 상한(계약 4장). 트랙 썸네일은 complete가 프로젝트 행을 잠근 채 저장소에 하나씩 확인하므로(인물 썸네일 20장과
# 합쳐 HEAD 60번 이하) 장수를 작게 둔다. 화면 입력이 10분 이하라 고객이 얼굴을 보고 고르기에는 40장이면 충분하다
MAX_TRACKS = 2000
MAX_TRACK_THUMBNAILS = 40


def _optional_artifact_name(name: str | None) -> str | None:
    return None if name is None else _artifact_name(name)


class TrackResult(BaseModel):
    model_config = _STRICT
    track_id: Id
    thumbnail_name: str | None  # 또렷한 얼굴이 없는 트랙은 null(키는 적는다)

    _check_name = field_validator("thumbnail_name")(_optional_artifact_name)


class PersonResult(BaseModel):
    model_config = _STRICT
    person_id: Id
    thumbnail_name: str
    tracks: Annotated[list[TrackResult], Field(min_length=1)] | None = None  # 선택 키. 예전 작업자는 보내지 않는다

    _check_name = field_validator("thumbnail_name")(_artifact_name)


class PreprocessResult(JobResult):
    media_kind: Literal["speech", "silent"]
    persons: list[PersonResult]

    @model_validator(mode="after")
    def _track_limits(self):
        tracks = [t for p in self.persons for t in p.tracks or ()]
        if len(tracks) > MAX_TRACKS:
            raise ValueError(f"트랙은 모두 {MAX_TRACKS}개 이하여야 한다")
        if sum(t.thumbnail_name is not None for t in tracks) > MAX_TRACK_THUMBNAILS:
            raise ValueError(f"트랙 썸네일은 모두 {MAX_TRACK_THUMBNAILS}장 이하여야 한다")
        return self


class SegmentResult(BaseModel):
    model_config = _STRICT
    segment_id: Id
    start: Seconds
    end: Seconds
    text: Annotated[Text, Field(max_length=2000)]


class AnalyzeResult(JobResult):
    transcript: list[SegmentResult] = []


class ShortResult(BaseModel):
    model_config = _STRICT
    short_id: Id
    title: Annotated[Text, Field(max_length=200)]
    style: SubtitleStyle
    start: Seconds
    end: Seconds
    edl: Edl
    post: OptionalWorkerPost = None  # 선택 키. 형식이 틀리면 버린다(작업은 실패시키지 않는다)

    @model_validator(mode="after")
    def _cuts_within_short(self):
        if any(c.start < self.start or c.end > self.end for c in self.edl.cuts):
            raise ValueError("cuts는 숏폼의 start~end 안에 있어야 한다")
        return self


class PromptNoteResult(BaseModel):
    """지시 문장을 얼마나 따랐는지(계약 4장). note는 공백만이면 안 된다."""

    model_config = _STRICT
    status: Literal["followed", "partial", "unmet"]
    note: Annotated[Text, Field(min_length=1, max_length=MAX_NOTE)]

    @model_validator(mode="after")
    def _domain_rules(self):
        try:
            self.to_prompt_note()
        except InvalidValue as e:
            raise ValueError(str(e)) from e  # pydantic은 ValueError만 검증 오류로 모은다
        return self

    def to_prompt_note(self) -> PromptNote:
        return PromptNote(PromptNoteStatus(self.status), self.note)


_NOTE_KEYS = set(PromptNoteResult.model_fields)


def _drop_invalid_note(value: Any, handler) -> PromptNoteResult | None:
    """노트는 덤이다. 형식이 틀리면 영상 결과를 살리고 노트만 버린다(받은 원문과 모르는 키 이름은 로그에 남기지 않는다)."""
    try:
        return handler(value)
    except ValidationError as e:
        errors = [(tuple(p if p in _NOTE_KEYS else "?" for p in err["loc"]), err["type"])
                  for err in e.errors(include_url=False, include_context=False, include_input=False)]
        logger.warning("작업자 결과의 prompt_note가 형식에 맞지 않아 버린다: %s", errors)
        return None


class PlanResult(JobResult):
    shorts: list[ShortResult]
    # 선택 키. 지시 문장이 있을 때만 작업자가 보낸다. 형식이 틀리면 버린다(작업은 실패시키지 않는다)
    prompt_note: Annotated[PromptNoteResult | None, WrapValidator(_drop_invalid_note)] = None


class OutputResult(BaseModel):
    model_config = _STRICT
    short_id: Id
    output_name: str
    duration: Annotated[float, Field(gt=0, le=60)] | None = None  # 음성을 넣어 길이가 달라진 홍보 영상만 보낸다

    _check_name = field_validator("output_name")(_artifact_name)


class RenderResult(JobResult):
    outputs: list[OutputResult]


class ComposeResult(JobResult):
    storyboard: Storyboard
    post: OptionalWorkerPost = None  # 선택 키. 형식이 틀리면 버린다(작업은 실패시키지 않는다)


class TravelComposeResult(ComposeResult):
    """여행일지 compose 결과. 구성표 장면 수 상한만 다르다."""

    storyboard: TravelStoryboard


class DiaryComposeResult(JobResult):
    """여행일지 영상·브이로그 diary_compose 결과."""

    storyboard: DiaryStoryboard
    post: OptionalWorkerPost = None  # 선택 키. 형식이 틀리면 버린다(작업은 실패시키지 않는다)


def parse_job_result(model: type[M], data: dict[str, Any]) -> M:
    """형식이 맞지 않으면 InvalidJobResult."""
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise InvalidJobResult(f"{model.__name__} 형식 오류: {e.errors(include_url=False, include_context=False, include_input=False)}") from e
