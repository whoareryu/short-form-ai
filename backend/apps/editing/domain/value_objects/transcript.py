"""자막 세그먼트 값 객체."""

import math
from dataclasses import dataclass

from apps.editing.domain.errors import InvalidValue


@dataclass(frozen=True)
class TranscriptSegment:
    segment_id: str
    start: float
    end: float
    text: str

    def __post_init__(self) -> None:
        if not self.segment_id:
            raise InvalidValue("segment_id가 비어 있다")
        if not (math.isfinite(self.start) and math.isfinite(self.end) and 0 <= self.start < self.end):
            raise InvalidValue(f"잘못된 구간: {self.start}~{self.end}")
