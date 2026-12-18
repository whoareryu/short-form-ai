"""instagram BC 조립."""

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends

from apps.instagram.adapter.outbound.clock.system_clock import SystemClock
from apps.instagram.adapter.outbound.graph.graph_message_sender import GraphMessageSender
from apps.instagram.adapter.outbound.repositories.sqlalchemy_reply_log import SqlAlchemyReplyLog
from apps.instagram.app.dtos.webhook_dtos import OutgoingReply
from apps.instagram.app.ports.input.autoreply_use_cases import ReceiveWebhook, SendReplies
from apps.instagram.app.ports.output.message_sender import MessageSender
from apps.instagram.app.use_cases.autoreply_use_cases import ReceiveWebhookService, SendRepliesService
from apps.instagram.domain.value_objects.reply_texts import ReplyTexts
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import SessionDep, get_session_factory

REPLIES_FILE = Path(__file__).resolve().parents[1] / "replies.json"


@dataclass(frozen=True)
class InstagramConfig:
    verify_token: str
    app_secret: str
    ig_user_id: str
    token: str


def get_instagram_config() -> InstagramConfig | None:
    """IG_AUTOREPLY_ENABLED가 참이고 비밀 값이 모두 있을 때만 설정을 준다. 아니면 None(웹훅 404)."""
    s = get_settings()
    config = InstagramConfig(s.ig_webhook_verify_token.get_secret_value(), s.ig_app_secret.get_secret_value(),
                             s.ig_user_id, s.ig_messaging_token.get_secret_value())
    return config if s.ig_autoreply_enabled and all(vars(config).values()) else None


ConfigDep = Annotated[InstagramConfig | None, Depends(get_instagram_config)]


@lru_cache(maxsize=1)
def load_reply_texts() -> ReplyTexts:
    data = json.loads(REPLIES_FILE.read_text(encoding="utf-8"))
    return ReplyTexts(tuple(data["keywords"]), data["keyword_reply"], data["default_dm_reply"])


def get_receive_webhook(session: SessionDep, config: ConfigDep) -> ReceiveWebhook:
    own_id = config.ig_user_id if config else ""
    return ReceiveWebhookService(SqlAlchemyReplyLog(session), SystemClock(), load_reply_texts(), own_id)


def get_message_sender(config: ConfigDep) -> MessageSender:
    if config is None:  # 라우터가 먼저 404로 막는다
        raise RuntimeError("인스타 자동 응답이 꺼져 있다")
    return GraphMessageSender(config.ig_user_id, config.token)


class _OwnTransactionSendReplies(SendReplies):
    """응답을 보낸 뒤 백그라운드에서 돈다. 요청 세션은 이미 닫혔으므로 자기 트랜잭션으로 결과를 기록한다."""

    def __init__(self, sender: MessageSender) -> None:
        self._sender = sender

    def execute(self, replies: list[OutgoingReply]) -> None:
        with get_session_factory().begin() as session:
            SendRepliesService(SqlAlchemyReplyLog(session), self._sender).execute(replies)


def get_send_replies(sender: Annotated[MessageSender, Depends(get_message_sender)]) -> SendReplies:
    return _OwnTransactionSendReplies(sender)
