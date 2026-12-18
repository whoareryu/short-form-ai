"""자동 응답 기록 포트."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime

from apps.instagram.domain.entities.auto_reply import AutoReply


class ReplyLog(ABC):
    @abstractmethod
    def add_if_new(self, reply: AutoReply) -> bool:
        """원본 id가 처음이면 넣고 True, 이미 있으면 False."""

    @abstractmethod
    def lock_sender(self, sender_id: str) -> None:
        """트랜잭션이 끝날 때까지 같은 보낸 사람의 판정을 한 줄로 세운다(동시에 온 DM이 둘 다 답하지 않게)."""

    @abstractmethod
    def dm_replied_since(self, sender_id: str, since: datetime) -> bool:
        """since 뒤에 이 사람에게 DM 답장을 보냈거나 보낼 차례인 기록이 있는지."""

    @abstractmethod
    def get(self, source_id: str) -> AutoReply | None: ...

    @abstractmethod
    def update(self, reply: AutoReply) -> None: ...


# 짧은 트랜잭션 하나 동안 쓸 기록을 연다. 백그라운드 보내기가 건마다 결과를 따로 기록할 때 쓴다
ReplyLogScope = Callable[[], AbstractContextManager[ReplyLog]]
