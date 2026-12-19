"""instagram BC 가짜(output port만)."""

from datetime import datetime

from apps.instagram.app.ports.output.clock import Clock
from apps.instagram.app.ports.output.message_sender import MessageSender
from apps.instagram.app.ports.output.reply_log import ReplyLog
from apps.instagram.domain.entities.auto_reply import AutoReply
from apps.instagram.domain.errors import ReplySendFailed
from apps.instagram.domain.value_objects.reply_kind import ReplyKind, ReplyResult


class FixedClock(Clock):
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


class FakeReplyLog(ReplyLog):
    def __init__(self) -> None:
        self.rows: dict[str, AutoReply] = {}
        self.locked: list[str] = []

    def add_if_new(self, reply: AutoReply) -> bool:
        if reply.source_id in self.rows:
            return False
        self.rows[reply.source_id] = reply
        return True

    def lock_sender(self, sender_id: str) -> None:
        self.locked.append(sender_id)

    def dm_replied_since(self, sender_id: str, since: datetime) -> bool:
        return any(r.kind == ReplyKind.DM and r.sender_id == sender_id and r.created_at >= since
                   and r.result in (ReplyResult.PENDING, ReplyResult.SENT) for r in self.rows.values())

    def get(self, source_id: str) -> AutoReply | None:
        return self.rows.get(source_id)

    def update(self, reply: AutoReply) -> None:
        self.rows[reply.source_id] = reply


class FakeSender(MessageSender):
    def __init__(self, fail: bool = False, crash_on: str = "") -> None:
        self.fail = fail
        self.crash_on = crash_on  # 이 받는 쪽이면 예상 못 한 예외
        self.sent: list[tuple[str, str, str]] = []  # (종류, 받는 쪽 id, 문구)

    def send_private_reply(self, comment_id: str, text: str) -> None:
        self._send("comment", comment_id, text)

    def send_message(self, recipient_id: str, text: str) -> None:
        self._send("dm", recipient_id, text)

    def _send(self, kind: str, to: str, text: str) -> None:
        if to == self.crash_on:
            raise RuntimeError("예상 못 한 오류")
        if self.fail:
            raise ReplySendFailed("그래프 응답 400")
        self.sent.append((kind, to, text))
