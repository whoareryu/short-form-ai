"""편집 결정서(EDL) v0. 원본 계약은 `docs/spec/edl.schema.json`이다."""

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from apps.editing.app.dtos.text import Text

# 알 수 없는 키(오타)와 inf·nan을 거부한다. inf·nan은 JSONB에 저장할 수 없다.
STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)
# 출력 길이와 비교할 때 허용하는 부동소수 오차(초). cut 길이를 더하는 순서에 따라 생기는 차이만 덮는다.
OUTPUT_EPSILON = 1e-6
# strict: "10"·true를 숫자로 바꾸지 않는다(JSON Schema와 같게). 정수는 실수로 받는다.
Seconds = Annotated[float, Field(ge=0, strict=True)]
Unit = Annotated[float, Field(ge=0, le=1, strict=True)]
MAX_WORDS = 250  # 자막 text 500자 안의 낱말 수 상한


def _span_ordered(model):
    if model.start >= model.end:
        raise ValueError("start < end 여야 한다")
    return model


class Cut(BaseModel):
    """원본 영상 기준 초."""

    model_config = STRICT
    start: Seconds
    end: Seconds
    _ordered = model_validator(mode="after")(_span_ordered)


class SubtitleCue(BaseModel):
    """출력 영상 기준 초."""

    model_config = STRICT
    start: Seconds
    end: Seconds
    _ordered = model_validator(mode="after")(_span_ordered)
    text: Annotated[Text, Field(max_length=500)]
    emphasis: Annotated[bool, Field(strict=True)] = False
    emphasis_words: list[Annotated[Text, Field(max_length=50)]] = Field(default=[], max_length=10)
    # 낱말마다 [start, end](출력 영상 기준 초). 하이라이트 자막이 말하는 낱말을 칠할 때 쓴다. 없으면 null
    word_times: list[Annotated[list[Seconds], Field(min_length=2, max_length=2)]] | None = Field(
        default=None, max_length=MAX_WORDS)

    @model_validator(mode="after")
    def _word_times_fit(self):
        if self.word_times is None:
            return self
        if len(self.word_times) != len(self.text.split()):
            raise ValueError("word_times는 text의 낱말 수와 같아야 한다")
        prev = self.start
        for start, end in self.word_times:
            if not prev <= start <= end <= self.end:
                raise ValueError("word_times는 시간순이고 자막 start~end 안에 있어야 한다")
            prev = start
        return self


class StickerCue(BaseModel):
    """출력 영상 기준 초. x·y는 화면 비율 좌표."""

    model_config = STRICT
    start: Seconds
    end: Seconds
    _ordered = model_validator(mode="after")(_span_ordered)
    tag: Annotated[Text, Field(min_length=1, max_length=50)]
    x: Unit
    y: Unit
    scale: Annotated[float, Field(ge=0.05, le=3, strict=True)] = 1


class ReframeKey(BaseModel):
    """출력 영상 기준 t초에 크롭 중심(cx, cy, 화면 비율)."""

    model_config = STRICT
    t: Seconds
    cx: Unit
    cy: Unit


class Edl(BaseModel):
    model_config = STRICT
    version: Literal[1]
    cuts: list[Cut] = Field(min_length=1)
    subtitles: list[SubtitleCue] = Field(default=[], max_length=2000)
    stickers: list[StickerCue] = Field(default=[], max_length=200)
    filter: Annotated[Text, Field(max_length=50)] | None = None
    blur_track_ids: list[Annotated[Text, Field(max_length=100)]] = Field(default=[], max_length=1000)
    reframe: list[ReframeKey] = Field(default=[], max_length=5000)
    hook_title: Annotated[Text, Field(max_length=40)] | None = None
    end_card: Annotated[Text, Field(max_length=100)] | None = None

    @field_validator("version", mode="before")
    @classmethod
    def _version_not_bool(cls, v):
        if isinstance(v, bool):  # true == 1 이라 Literal[1]을 통과한다
            raise ValueError("version은 정수 1이어야 한다")
        return v

    @model_validator(mode="after")
    def _cuts_ordered(self):
        for prev, cur in zip(self.cuts, self.cuts[1:]):
            if cur.start < prev.end:
                raise ValueError("cuts는 시간순이고 겹치지 않아야 한다")
        return self

    @model_validator(mode="after")
    def _output_times_within_duration(self):
        # 출력 길이는 cut 길이의 합이다. 끝 시각이 출력 길이와 같은 것은 허용한다.
        limit = math.fsum(c.end - c.start for c in self.cuts) + OUTPUT_EPSILON
        if any(s.end > limit for s in self.subtitles):
            raise ValueError("subtitles는 출력 길이(cut 길이의 합) 안에 있어야 한다")
        if any(s.end > limit for s in self.stickers):
            raise ValueError("stickers는 출력 길이(cut 길이의 합) 안에 있어야 한다")
        if any(k.t > limit for k in self.reframe):
            raise ValueError("reframe의 t는 출력 길이(cut 길이의 합) 이하여야 한다")
        return self
