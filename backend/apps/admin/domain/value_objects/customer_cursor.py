"""고객 목록 커서. 정렬은 (최근 활동, id) 내림차순이고 커서는 마지막 행의 그 두 값이다."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from apps.admin.domain.errors import InvalidCursor

_SEP = "|"


@dataclass(frozen=True)
class CustomerCursor:
    last_active_at: datetime
    user_id: UUID

    def encode(self) -> str:
        return f"{self.last_active_at.isoformat()}{_SEP}{self.user_id}"

    @classmethod
    def parse(cls, value: str) -> "CustomerCursor":
        at, sep, user_id = value.partition(_SEP)
        try:
            parsed = cls(datetime.fromisoformat(at), UUID(user_id))
        except ValueError as e:
            raise InvalidCursor("커서를 읽을 수 없어요") from e
        if not sep or parsed.last_active_at.tzinfo is None:
            raise InvalidCursor("커서를 읽을 수 없어요")
        return parsed
