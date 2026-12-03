"""숏폼 값 객체."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from apps.editing.domain.errors import InvalidValue
from apps.editing.domain.value_objects.statuses import SubtitleStyle


@dataclass(frozen=True)
class Short:
    """edl은 도메인이 해석하지 않는 불투명한 값이다. 생성 시 얕은 복사본을 둔다."""

    short_id: str
    index: int
    title: str
    style: SubtitleStyle
    start: float
    end: float
    edl: Mapping[str, Any] = field(hash=False)
    output_name: str | None = None

    def __post_init__(self) -> None:
        if not self.short_id:
            raise InvalidValue("short_id가 비어 있다")
        if self.index < 0:
            raise InvalidValue(f"잘못된 index: {self.index}")
        if not (math.isfinite(self.start) and math.isfinite(self.end) and 0 <= self.start < self.end):
            raise InvalidValue(f"잘못된 구간: {self.start}~{self.end}")
        object.__setattr__(self, "edl", dict(self.edl))

    def with_output(self, name: str) -> "Short":
        return replace(self, output_name=name)
