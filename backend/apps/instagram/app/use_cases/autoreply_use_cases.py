"""인스타 자동 응답(docs/design/instagram-autoreply.md).

댓글에 키워드가 있으면 비공개 답장, DM은 같은 사람에게 24시간에 한 번(키워드면 그 키워드의 문구, 아니면 기본 문구).
echo와 우리 계정이 쓴 것은 기록하지 않고 넘긴다. 같은 원본 id는 기록의 유일 키로 한 번만 처리한다.
"""

import logging
from datetime import timedelta

from apps.instagram.app.dtos.webhook_dtos import IncomingEvent, OutgoingReply
from apps.instagram.app.ports.input.autoreply_use_cases import ReceiveWebhook, SendReplies
from apps.instagram.app.ports.output.clock import Clock
from apps.instagram.app.ports.output.message_sender import MessageSender
from apps.instagram.app.ports.output.reply_log import ReplyLog, ReplyLogScope
from apps.instagram.domain.entities.auto_reply import AutoReply
from apps.instagram.domain.errors import ReplySendFailed
from apps.instagram.domain.value_objects.reply_kind import ReplyKind
from apps.instagram.domain.value_objects.reply_texts import ReplyTexts
from apps.instagram.domain.value_objects.short_id import short_id

DM_EVERY = timedelta(hours=24)
logger = logging.getLogger(__name__)


class ReceiveWebhookService(ReceiveWebhook):
    def __init__(self, log: ReplyLog, clock: Clock, texts: ReplyTexts, own_id: str) -> None:
        self._log = log
        self._clock = clock
        self._texts = texts
        self._own_id = own_id

    def _reply_text(self, event: IncomingEvent) -> str | None:
        keyword_reply = self._texts.reply_for(event.text)
        if event.kind == ReplyKind.COMMENT:
            return keyword_reply
        self._log.lock_sender(event.sender_id)
        if self._log.dm_replied_since(event.sender_id, self._clock.now() - DM_EVERY):
            return None
        return keyword_reply or self._texts.default_dm_reply

    def execute(self, events: list[IncomingEvent]) -> list[OutgoingReply]:
        out: list[OutgoingReply] = []
        for event in events:
            if event.is_echo or event.sender_id == self._own_id or not event.source_id or not event.sender_id:
                continue
            text = self._reply_text(event)
            reply = AutoReply.receive(event.kind, event.source_id, event.sender_id, self._clock.now(), text is not None)
            if self._log.add_if_new(reply) and text is not None:
                out.append(OutgoingReply(kind=event.kind, source_id=event.source_id, sender_id=event.sender_id,
                                         text=text))
        return out


class SendRepliesService(SendReplies):
    """보내기는 트랜잭션 밖에서 하고, 결과는 건마다 짧은 트랜잭션으로 기록한다. 한 건이 실패해도 다음 건은 계속한다."""

    def __init__(self, log_scope: ReplyLogScope, sender: MessageSender) -> None:
        self._log_scope = log_scope
        self._sender = sender

    def _send(self, out: OutgoingReply) -> bool:
        try:
            if out.kind == ReplyKind.COMMENT:
                self._sender.send_private_reply(out.source_id, out.text)
            else:
                self._sender.send_message(out.sender_id, out.text)
        except ReplySendFailed as e:
            logger.warning("인스타 자동 응답 실패: %s %s (%s)", out.kind, short_id(out.source_id), e)
            return False
        except Exception:
            logger.exception("인스타 자동 응답 중 예상 못 한 오류: %s %s", out.kind, short_id(out.source_id))
            return False
        return True

    def execute(self, replies: list[OutgoingReply]) -> None:
        for out in replies:
            sent = self._send(out)
            try:
                with self._log_scope() as log:
                    reply = log.get(out.source_id)
                    if reply is None:
                        continue
                    if sent:
                        reply.mark_sent()
                    else:
                        reply.mark_failed()
                    log.update(reply)
            except Exception:
                logger.exception("인스타 자동 응답 결과를 기록하지 못했다: %s %s", out.kind, short_id(out.source_id))
