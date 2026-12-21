"""그래프 API로 인스타 메시지를 보낸다(Instagram API 통합 로그인 구성, 비즈니스용 Facebook 로그인).

비공개 답장과 DM 모두 POST graph.facebook.com/v27.0/{IG_USER_ID}/messages, Bearer 토큰.
토큰과 받는 쪽 id 원문은 오류 메시지와 로그에 넣지 않는다. 재시도하지 않는다.
"""

import httpx

from apps.instagram.app.ports.output.message_sender import MessageSender
from apps.instagram.domain.errors import ReplySendFailed
from apps.instagram.domain.value_objects.short_id import short_id

GRAPH = "https://graph.facebook.com"
VERSION = "v27.0"
TIMEOUT_SECONDS = 10  # 조립 지점이 만드는 클라이언트의 시간 제한


class GraphMessageSender(MessageSender):
    def __init__(self, ig_user_id: str, token: str, client: httpx.Client) -> None:
        self._url = f"{GRAPH}/{VERSION}/{ig_user_id}/messages"
        self._token = token
        self._client = client  # 연결 풀은 조립 지점이 하나 만들어 함께 쓴다

    def send_private_reply(self, comment_id: str, text: str) -> None:
        self._post({"comment_id": comment_id}, text)

    def send_message(self, recipient_id: str, text: str) -> None:
        self._post({"id": recipient_id}, text)

    def _post(self, recipient: dict[str, str], text: str) -> None:
        try:
            res = self._client.post(self._url, headers={"Authorization": f"Bearer {self._token}"},
                                    json={"recipient": recipient, "message": {"text": text}})
        except httpx.HTTPError as e:
            raise ReplySendFailed(f"그래프 연결 실패({type(e).__name__})") from None
        if res.status_code != 200:
            try:
                reason = str(res.json()["error"]["message"])
            except (ValueError, KeyError, TypeError):
                reason = ""
            for raw in recipient.values():  # 그래프가 받는 쪽 id를 메시지에 되돌려 줄 수 있다
                reason = reason.replace(raw, short_id(raw))
            reason = reason[:200]
            raise ReplySendFailed(f"그래프 응답 {res.status_code} {reason}".strip())
