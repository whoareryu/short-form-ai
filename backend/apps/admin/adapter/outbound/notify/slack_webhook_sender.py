"""슬랙 incoming webhook으로 보낸다. 주소는 비밀값이라 오류 메시지에 넣지 않는다."""

import httpx

from apps.admin.app.ports.output.alert_sender import AlertSender
from apps.admin.domain.errors import AlertSendFailed

TIMEOUT_SECONDS = 10


class SlackWebhookSender(AlertSender):
    def __init__(self, url: str, client: httpx.Client | None = None) -> None:
        self._url = url
        self._client = client or httpx.Client(timeout=TIMEOUT_SECONDS)

    def send(self, text: str) -> None:
        try:
            response = self._client.post(self._url, json={"text": text})
        except (httpx.HTTPError, httpx.InvalidURL) as e:  # 주소 형식 오류 메시지에도 주소가 담길 수 있다
            raise AlertSendFailed(f"웹훅 연결 실패({type(e).__name__})") from None
        if response.status_code != 200:
            raise AlertSendFailed(f"웹훅 응답 {response.status_code}")
