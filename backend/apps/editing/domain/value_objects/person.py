"""인물 값 객체."""

from dataclasses import dataclass

from apps.editing.domain.errors import InvalidValue


@dataclass(frozen=True)
class Person:
    person_id: str
    thumbnail_name: str

    def __post_init__(self) -> None:
        if not self.person_id:
            raise InvalidValue("person_id가 비어 있다")
