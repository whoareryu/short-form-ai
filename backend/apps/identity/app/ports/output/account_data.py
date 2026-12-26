"""사용자가 다른 곳(로그인 세션·프로젝트·영상·기록)에 남긴 데이터 포트. 회원 삭제가 쓴다."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID


class AccountData(ABC):
    @abstractmethod
    def busy(self, user_id: UUID) -> bool:
        """처리 중인 영상 작업이 있는가."""

    @abstractmethod
    def count(self, user_id: UUID) -> dict[str, int]:
        """지우거나 끊을 행·객체 수(이름 → 수)."""

    @abstractmethod
    def erase(self, user_id: UUID) -> dict[str, int]:
        """지우고 지운 수를 돌려준다."""

    @abstractmethod
    def erased(self, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        """사용자 행까지 지운 뒤 알린다(삭제 감사 기록)."""
