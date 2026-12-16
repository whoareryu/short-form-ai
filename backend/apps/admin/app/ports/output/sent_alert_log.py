"""보낸 알림 기록 포트. 같은 규칙·같은 키를 6시간에 한 번만 보내려고 둔다."""

from abc import ABC, abstractmethod
from datetime import datetime


class SentAlertLog(ABC):
    @abstractmethod
    def sent_since(self, since: datetime) -> set[tuple[str, str]]:
        """since 뒤에 보낸 (규칙, 키)."""

    @abstractmethod
    def add(self, rule: str, key: str, at: datetime) -> None: ...

    @abstractmethod
    def delete_before(self, before: datetime) -> int:
        """before 전에 보낸 기록을 지우고 지운 수를 돌려준다."""
