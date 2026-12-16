"""관리자 알림 보내기 포트(슬랙 incoming webhook)."""

from abc import ABC, abstractmethod


class AlertSender(ABC):
    @abstractmethod
    def send(self, text: str) -> None:
        """text를 보낸다. 실패하면 AlertSendFailed."""
