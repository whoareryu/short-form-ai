"""그래프 API 보내기 어댑터. 네트워크 대신 httpx.MockTransport를 쓴다."""

import json

import httpx
import pytest

from apps.instagram.adapter.outbound.graph.graph_message_sender import GraphMessageSender
from apps.instagram.domain.errors import ReplySendFailed

TOKEN = "secret-page-token"


def sender(handle) -> GraphMessageSender:
    return GraphMessageSender("1784", TOKEN, httpx.Client(transport=httpx.MockTransport(handle)))


def test_private_reply_and_message_post_to_ig_user_messages():
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
        return httpx.Response(200, json={"recipient_id": "r", "message_id": "m"})

    s = sender(handle)
    s.send_private_reply("c1", "안내")
    s.send_message("igsid", "기본")
    url = "https://graph.facebook.com/v27.0/1784/messages"
    assert seen == [
        (url, f"Bearer {TOKEN}", {"recipient": {"comment_id": "c1"}, "message": {"text": "안내"}}),
        (url, f"Bearer {TOKEN}", {"recipient": {"id": "igsid"}, "message": {"text": "기본"}}),
    ]


@pytest.mark.parametrize("handle", [
    lambda request: httpx.Response(400, json={"error": {"message": "bad", "code": 10}}),
    lambda request: (_ for _ in ()).throw(httpx.ConnectError("boom", request=request)),
])
def test_failure_raises_without_token(handle):
    with pytest.raises(ReplySendFailed) as caught:
        sender(handle).send_private_reply("c1", "안내")
    assert TOKEN not in str(caught.value)


def test_failure_message_hides_full_recipient_id_and_stays_short():
    long_id = "18012345678901234"
    message = f"Invalid comment {long_id} " + "x" * 500

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": message}})

    with pytest.raises(ReplySendFailed) as caught:
        sender(handle).send_private_reply(long_id, "안내")
    text = str(caught.value)
    assert long_id not in text and "180123…" in text and len(text) < 250
