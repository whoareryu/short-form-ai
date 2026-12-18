"""자동 응답 기록 포트."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.instagram.domain.entities.auto_reply import AutoReply


class ReplyLog(ABC):
    @abstractmethod
    def add_if_new(self, reply: AutoReply) -> bool:
        """원본 id가 처음이면 넣고 True, 이미 있으면 False."""

    @abstractmethod
    def dm_replied_since(self, sender_id: str, since: datetime) -> bool:
        """since 뒤에 이 사람에게 DM 답장을 보냈거나 보낼 차례인 기록이 있는지."""

    @abstractmethod
    def get(self, source_id: str) -> AutoReply | None: ...

    @abstractmethod
    def update(self, reply: AutoReply) -> None: ...
