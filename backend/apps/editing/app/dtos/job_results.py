"""작업 종류별 결과 형식."""

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from apps.editing.app.dtos.text import Text
from apps.editing.domain.errors import InvalidArtifactName, InvalidJobResult
from apps.editing.domain.value_objects.artifact_name import validate_artifact_name
from apps.editing.domain.value_objects.statuses import JobKind, SubtitleStyle


# 알 수 없는 키(오타)와 inf·nan을 거부한다. inf·nan은 JSONB에 저장할 수 없다.
_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
Id = Annotated[Text, Field(min_length=1, max_length=100)]


def _json_safe(edl: dict[str, Any]) -> dict[str, Any]:
    # allow_nan=False는 inf·nan에서 ValueError. NUL은 \u0000으로 직렬화된다(보수적으로 거부).
    if "\\u0000" in json.dumps(edl, allow_nan=False):
        raise ValueError("NUL 문자는 허용되지 않는다")
    return edl


def _artifact_name(name: str) -> str:
    try:
        return validate_artifact_name(name)
    except InvalidArtifactName as e:
        raise ValueError(str(e)) from e  # pydantic은 ValueError만 검증 오류로 모은다


class PersonResult(BaseModel):
    model_config = _STRICT
    person_id: Id
    thumbnail_name: str

    _check_name = field_validator("thumbnail_name")(_artifact_name)


class PreprocessResult(BaseModel):
    model_config = _STRICT
    media_kind: Literal["speech", "silent"]
    persons: list[PersonResult]


class SegmentResult(BaseModel):
    model_config = _STRICT
    segment_id: Id
    start: float
    end: float
    text: Annotated[Text, Field(max_length=2000)]


class AnalyzeResult(BaseModel):
    model_config = _STRICT
    transcript: list[SegmentResult] = []


class ShortResult(BaseModel):
    model_config = _STRICT
    short_id: Id
    title: Annotated[Text, Field(max_length=200)]
    style: SubtitleStyle
    start: float
    end: float
    edl: dict[str, Any]

    _check_edl = field_validator("edl")(_json_safe)


class PlanResult(BaseModel):
    model_config = _STRICT
    shorts: list[ShortResult]


class OutputResult(BaseModel):
    model_config = _STRICT
    short_id: Id
    output_name: str

    _check_name = field_validator("output_name")(_artifact_name)


class RenderResult(BaseModel):
    model_config = _STRICT
    outputs: list[OutputResult]


RESULT_TYPES: dict[JobKind, type[BaseModel]] = {
    JobKind.PREPROCESS: PreprocessResult,
    JobKind.ANALYZE: AnalyzeResult,
    JobKind.PLAN: PlanResult,
    JobKind.RENDER: RenderResult,
}


def parse_job_result(kind: JobKind, data: dict[str, Any]) -> BaseModel:
    """형식이 맞지 않으면 InvalidJobResult."""
    try:
        return RESULT_TYPES[kind].model_validate(data)
    except ValidationError as e:
        raise InvalidJobResult(f"{kind} 결과 형식 오류: {e.errors(include_url=False, include_context=False, include_input=False)}") from e
