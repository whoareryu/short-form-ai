"""인물 값 객체."""

from dataclasses import dataclass

from apps.editing.domain.errors import InvalidValue


@dataclass(frozen=True)
class PersonTrack:
    """인물에 묶인 얼굴 트랙 하나(analysis/faces.json의 track_id). 또렷한 얼굴이 없는 트랙은 썸네일이 없다."""

    track_id: str
    thumbnail_name: str | None = None

    def __post_init__(self) -> None:
        if not self.track_id:
            raise InvalidValue("track_id가 비어 있다")


@dataclass(frozen=True)
class Person:
    """전처리가 묶은 인물 또는 사용자가 나눠 만든 인물.

    merged_into는 사용자가 이 인물을 합쳐 넣은 대표 인물 id(합치지 않았으면 None).
    tracks는 이 인물의 얼굴 트랙(트랙 목록을 주지 않는 예전 작업자 결과는 None).
    split_from은 사용자가 나눠 만든 인물일 때 떼어 낸 인물 id(작업자가 만든 인물은 None)."""

    person_id: str
    thumbnail_name: str
    merged_into: str | None = None
    tracks: tuple[PersonTrack, ...] | None = None
    split_from: str | None = None

    def __post_init__(self) -> None:
        if not self.person_id:
            raise InvalidValue("person_id가 비어 있다")

    @property
    def group_id(self) -> str:
        return self.merged_into or self.person_id
