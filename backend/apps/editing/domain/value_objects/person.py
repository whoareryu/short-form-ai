"""인물 값 객체."""

from dataclasses import dataclass

from apps.editing.domain.errors import InvalidValue


@dataclass(frozen=True)
class Person:
    """전처리가 묶은 인물. merged_into는 사용자가 이 인물을 합쳐 넣은 대표 인물 id(합치지 않았으면 None)."""

    person_id: str
    thumbnail_name: str
    merged_into: str | None = None

    def __post_init__(self) -> None:
        if not self.person_id:
            raise InvalidValue("person_id가 비어 있다")

    @property
    def group_id(self) -> str:
        return self.merged_into or self.person_id
