"""웹훅 본문 → 유스케이스 입력."""

from apps.instagram.adapter.inbound.api.schemas.webhook_schemas import CommentValue, WebhookBody
from apps.instagram.app.dtos.webhook_dtos import IncomingEvent


def to_events(body: WebhookBody) -> list[IncomingEvent]:
    events: list[IncomingEvent] = []
    for entry in body.entry:
        for change in entry.changes:
            if change.field == "comments":
                value = CommentValue.model_validate(change.value)
                events.append(IncomingEvent(kind="comment", source_id=value.id, sender_id=value.from_.id,
                                            text=value.text))
        for item in entry.messaging:
            if item.message is not None:
                events.append(IncomingEvent(kind="dm", source_id=item.message.mid, sender_id=item.sender.id,
                                            text=item.message.text, is_echo=item.message.is_echo))
    return events
