"""인스타 메시지 보내기 포트(그래프 API). 실패하면 ReplySendFailed."""

from abc import ABC, abstractmethod


class MessageSender(ABC):
    @abstractmethod
    def send_private_reply(self, comment_id: str, text: str) -> None:
        """댓글 단 사람에게 비공개 답장(recipient.comment_id)."""

    @abstractmethod
    def send_message(self, recipient_id: str, text: str) -> None:
        """IGSID에게 DM(recipient.id)."""
