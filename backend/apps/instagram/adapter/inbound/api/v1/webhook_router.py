"""메타 인스타 웹훅(docs/design/instagram-autoreply.md).

GET은 구독 확인(hub.challenge를 text/plain으로), POST는 서명을 확인하고 저장한 뒤 바로 200을 주고
보내기는 백그라운드에서 한다. 자동 응답이 꺼져 있으면 둘 다 404.
"""

import hashlib
import hmac
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError

from apps.instagram.adapter.inbound.api.schemas.webhook_schemas import WebhookBody
from apps.instagram.adapter.inbound.mappers.webhook_mappers import to_events
from apps.instagram.app.ports.input.autoreply_use_cases import ReceiveWebhook, SendReplies
from apps.instagram.dependencies.instagram_dependencies import (
    ConfigDep,
    InstagramConfig,
    get_receive_webhook,
    get_send_replies,
)

router = APIRouter(prefix="/api/instagram", tags=["instagram"], include_in_schema=False)


def require_enabled(config: ConfigDep) -> InstagramConfig:
    if config is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return config


EnabledConfig = Annotated[InstagramConfig, Depends(require_enabled)]


@router.get("/webhook", response_class=PlainTextResponse, dependencies=[Depends(require_enabled)])
def verify_subscription(
    config: EnabledConfig,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge")] = "",
) -> str:
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), config.verify_token.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "확인 토큰이 맞지 않는다")
    return challenge


@router.post("/webhook", dependencies=[Depends(require_enabled)])
async def receive(
    request: Request,
    config: EnabledConfig,
    background: BackgroundTasks,
    use_case: Annotated[ReceiveWebhook, Depends(get_receive_webhook)],
    send: Annotated[SendReplies, Depends(get_send_replies)],
) -> dict[str, str]:
    raw = await request.body()
    expected = "sha256=" + hmac.new(config.app_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get("x-hub-signature-256", "").encode(), expected.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "서명이 맞지 않는다")
    try:
        body = WebhookBody.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "웹훅 본문을 읽을 수 없다") from None
    replies = await run_in_threadpool(use_case.execute, to_events(body))  # DB 호출이 이벤트 루프를 막지 않게
    if replies:
        background.add_task(send.execute, replies)
    return {"status": "ok"}
