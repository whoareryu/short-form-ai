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


# 경로마다 다른 의존성보다 앞에 둔다. 의존성은 매개변수 순서로 풀리므로 꺼져 있으면 보내기 조립 전에 404가 난다
EnabledConfig = Annotated[InstagramConfig, Depends(require_enabled)]


@router.get("/webhook", response_class=PlainTextResponse)
def verify_subscription(
    config: EnabledConfig,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge")] = "",
) -> str:
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), config.verify_token.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "확인 토큰이 맞지 않는다")
    return challenge


@router.post("/webhook")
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
    replies = await run_in_threadpool(use_case.execute, to_events(raw))  # DB 호출이 이벤트 루프를 막지 않게
    if replies:
        background.add_task(send.execute, replies)
    return {"status": "ok"}
