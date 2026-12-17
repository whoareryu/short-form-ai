"""숏폼 값 객체."""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from apps.editing.domain.errors import InvalidValue
from apps.editing.domain.value_objects.post import Post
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
    rendered_at: datetime | None = None  # 출력이 마지막으로 만들어진 시각. 재렌더도 같은 output_name을 써서 이것으로 구별한다
    post: Post | None = None  # 함께 내는 글. 작업자가 보내지 않았으면 None

    def __post_init__(self) -> None:
        if not self.short_id:
            raise InvalidValue("short_id가 비어 있다")
        if self.index < 0:
            raise InvalidValue(f"잘못된 index: {self.index}")
        if not (math.isfinite(self.start) and math.isfinite(self.end) and 0 <= self.start < self.end):
            raise InvalidValue(f"잘못된 구간: {self.start}~{self.end}")
        object.__setattr__(self, "edl", dict(self.edl))

    def with_output(self, name: str, rendered_at: datetime | None = None) -> "Short":
        return replace(self, output_name=name, rendered_at=rendered_at)
