"""웹훅 이벤트와 보낼 답장."""

from pydantic import BaseModel

from apps.instagram.domain.value_objects.reply_kind import ReplyKind


class IncomingEvent(BaseModel):
    kind: ReplyKind
    source_id: str
    sender_id: str
    text: str = ""
    is_echo: bool = False


class OutgoingReply(BaseModel):
    kind: ReplyKind
    source_id: str  # 댓글이면 비공개 답장의 받는 쪽(comment_id)
    sender_id: str  # DM이면 받는 쪽(IGSID)
    text: str
