"""AutoReply ↔ ORM."""

from uuid import uuid4

from apps.instagram.adapter.outbound.orms.auto_reply_orm import InstagramAutoReplyOrm
from apps.instagram.domain.entities.auto_reply import AutoReply
from apps.instagram.domain.value_objects.reply_kind import ReplyKind, ReplyResult


def to_row(reply: AutoReply) -> dict:
    return {"id": uuid4(), "kind": reply.kind.value, "source_id": reply.source_id, "sender_id": reply.sender_id,
            "result": reply.result.value, "created_at": reply.created_at}


def to_entity(orm: InstagramAutoReplyOrm) -> AutoReply:
    return AutoReply(ReplyKind(orm.kind), orm.source_id, orm.sender_id, ReplyResult(orm.result), orm.created_at)
