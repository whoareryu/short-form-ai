"""인스타 자동 응답 유스케이스 인터페이스."""

from abc import ABC, abstractmethod

from apps.instagram.app.dtos.webhook_dtos import IncomingEvent, OutgoingReply


class ReceiveWebhook(ABC):
    @abstractmethod
    def execute(self, events: list[IncomingEvent]) -> list[OutgoingReply]:
        """이벤트를 기록하고 보낼 답장을 돌려준다(같은 원본 id는 한 번만)."""


class SendReplies(ABC):
    @abstractmethod
    def execute(self, replies: list[OutgoingReply]) -> None:
        """답장을 보내고 결과(sent/failed)를 기록한다. 재시도하지 않는다."""
