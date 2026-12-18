"""웹훅 본문 → 유스케이스 입력.

서명이 맞는 본문은 메타가 보낸 것이다. 400·500을 주면 메타가 같은 본문을 계속 다시 보내므로
모양이 틀린 항목은 경고 로그만 남기고 건너뛴다(본문 내용은 로그에 넣지 않는다).
"""

import json
import logging
from typing import Any

from pydantic import BaseModel, ValidationError

from apps.instagram.adapter.inbound.api.schemas.webhook_schemas import (
    Change,
    CommentValue,
    Entry,
    Messaging,
    WebhookBody,
)
from apps.instagram.app.dtos.webhook_dtos import IncomingEvent

logger = logging.getLogger(__name__)


def _read[M: BaseModel](model: type[M], data: Any) -> M | None:
    try:
        return model.model_validate(data)
    except ValidationError as e:
        logger.warning("인스타 웹훅 항목을 읽지 못해 건너뛴다: %s (%d곳)", model.__name__, e.error_count())
        return None


def _comment(data: Any) -> IncomingEvent | None:
    change = _read(Change, data)
    if change is None or change.field != "comments":
        return None
    value = _read(CommentValue, change.value)
    if value is None:
        return None
    return IncomingEvent(kind="comment", source_id=value.id, sender_id=value.from_.id, text=value.text)


def _dm(data: Any) -> IncomingEvent | None:
    item = _read(Messaging, data)
    if item is None or item.message is None:
        return None
    message = item.message
    return IncomingEvent(kind="dm", source_id=message.mid, sender_id=item.sender.id, text=message.text,
                         is_echo=message.is_echo)


def to_events(raw: bytes) -> list[IncomingEvent]:
    body = _read(WebhookBody, _json(raw))
    if body is None:
        return []
    events: list[IncomingEvent] = []
    for data in body.entry:
        entry = _read(Entry, data)
        if entry is None:
            continue
        events += [e for e in map(_comment, entry.changes) if e]
        events += [e for e in map(_dm, entry.messaging) if e]
    return events


def _json(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        logger.warning("인스타 웹훅 본문이 JSON이 아니라 건너뛴다")
        return None
