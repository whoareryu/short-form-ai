"""instagram BC 조립."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends

from apps.instagram.adapter.outbound.clock.system_clock import SystemClock
from apps.instagram.adapter.outbound.graph.graph_message_sender import TIMEOUT_SECONDS, GraphMessageSender
from apps.instagram.adapter.outbound.repositories.sqlalchemy_reply_log import SqlAlchemyReplyLog
from apps.instagram.app.ports.input.autoreply_use_cases import ReceiveWebhook, SendReplies
from apps.instagram.app.ports.output.message_sender import MessageSender
from apps.instagram.app.ports.output.reply_log import ReplyLog
from apps.instagram.app.use_cases.autoreply_use_cases import ReceiveWebhookService, SendRepliesService
from apps.instagram.domain.value_objects.reply_texts import KeywordReply, ReplyTexts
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
    pairs = tuple(KeywordReply(tuple(kr["keywords"]), kr["reply"]) for kr in data["keyword_replies"])
    return ReplyTexts(pairs, data["default_dm_reply"])


def get_receive_webhook(session: SessionDep, config: ConfigDep) -> ReceiveWebhook:
    own_id = config.ig_user_id if config else ""
    return ReceiveWebhookService(SqlAlchemyReplyLog(session), SystemClock(), load_reply_texts(), own_id)


@lru_cache(maxsize=1)
def _http() -> httpx.Client:
    """그래프 API 호출에 함께 쓰는 연결 풀. 요청마다 만들지 않는다."""
    return httpx.Client(timeout=TIMEOUT_SECONDS)


def get_message_sender(config: ConfigDep) -> MessageSender:
    if config is None:  # 라우터의 require_enabled가 먼저 404로 막는다
        raise RuntimeError("인스타 자동 응답이 꺼져 있다")
    return GraphMessageSender(config.ig_user_id, config.token, _http())


@contextmanager
def _own_transaction_log() -> Iterator[ReplyLog]:
    """응답을 보낸 뒤 백그라운드에서 쓴다. 요청 세션은 이미 닫혔으므로 짧은 트랜잭션을 따로 연다."""
    with get_session_factory().begin() as session:
        yield SqlAlchemyReplyLog(session)


def get_send_replies(sender: Annotated[MessageSender, Depends(get_message_sender)]) -> SendReplies:
    return SendRepliesService(_own_transaction_log, sender)
