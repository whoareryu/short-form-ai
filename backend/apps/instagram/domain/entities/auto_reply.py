"""자동 응답 기록 하나. 사람이 쓴 댓글·메시지 본문은 담지 않는다(개인정보 최소)."""

from dataclasses import dataclass
from datetime import datetime

from apps.instagram.domain.value_objects.reply_kind import ReplyKind, ReplyResult


@dataclass
class AutoReply:
    kind: ReplyKind
    source_id: str  # 댓글 id 또는 메시지 mid. 유일
    sender_id: str
    result: ReplyResult
    created_at: datetime

    @classmethod
    def receive(cls, kind: ReplyKind, source_id: str, sender_id: str, at: datetime, reply: bool) -> "AutoReply":
        return cls(kind, source_id, sender_id, ReplyResult.PENDING if reply else ReplyResult.SKIPPED, at)

    def mark_sent(self) -> None:
        self._finish(ReplyResult.SENT)

    def mark_failed(self) -> None:
        self._finish(ReplyResult.FAILED)

    def _finish(self, result: ReplyResult) -> None:
        if self.result != ReplyResult.PENDING:
            raise ValueError(f"보낼 차례가 아닌 기록이다({self.result})")
        self.result = result
