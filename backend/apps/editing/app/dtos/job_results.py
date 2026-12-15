"""작업 종류별 결과 형식."""

from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from apps.editing.app.dtos.edl import STRICT as _STRICT
from apps.editing.app.dtos.edl import Edl, Seconds
from apps.editing.app.dtos.storyboard import Storyboard
from apps.editing.app.dtos.text import Text
from apps.editing.domain.errors import InvalidArtifactName, InvalidJobResult
from apps.editing.domain.value_objects.artifact_name import validate_artifact_name
from apps.editing.domain.value_objects.statuses import SubtitleStyle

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


class PersonResult(BaseModel):
    model_config = _STRICT
    person_id: Id
    thumbnail_name: str

    _check_name = field_validator("thumbnail_name")(_artifact_name)


class PreprocessResult(JobResult):
    media_kind: Literal["speech", "silent"]
    persons: list[PersonResult]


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

    @model_validator(mode="after")
    def _cuts_within_short(self):
        if any(c.start < self.start or c.end > self.end for c in self.edl.cuts):
            raise ValueError("cuts는 숏폼의 start~end 안에 있어야 한다")
        return self


class PlanResult(JobResult):
    shorts: list[ShortResult]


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


def parse_job_result(model: type[M], data: dict[str, Any]) -> M:
    """형식이 맞지 않으면 InvalidJobResult."""
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise InvalidJobResult(f"{model.__name__} 형식 오류: {e.errors(include_url=False, include_context=False, include_input=False)}") from e
