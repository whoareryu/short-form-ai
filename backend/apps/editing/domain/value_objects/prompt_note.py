"""지시 문장을 plan이 얼마나 따랐는지 작업자가 알린 노트. 결과 화면에 그대로 보인다."""

from dataclasses import dataclass
from enum import StrEnum

from apps.editing.domain.errors import InvalidValue

MAX_NOTE = 200


class PromptNoteStatus(StrEnum):
    FOLLOWED = "followed"  # 지시대로 골랐다
    PARTIAL = "partial"  # 규칙과 부딪혔거나 맞는 장면이 부족해 일부만 따랐다
    UNMET = "unmet"  # 맞는 장면을 찾지 못해 평소 방식으로 골랐다


@dataclass(frozen=True)
class PromptNote:
    status: PromptNoteStatus
    note: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", PromptNoteStatus(self.status))
        if "\x00" in self.note:
            raise InvalidValue("노트에 NUL 문자를 쓸 수 없다")  # PostgreSQL jsonb에 저장할 수 없다
        if not 1 <= len(self.note) <= MAX_NOTE or not self.note.strip():
            raise InvalidValue(f"노트는 1~{MAX_NOTE}자여야 한다")
