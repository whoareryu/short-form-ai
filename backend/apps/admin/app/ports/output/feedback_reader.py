"""다른 BC(editing)의 숏폼 평가를 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.admin.app.dtos.feedback_dtos import FeedbackCounts, FeedbackRow


class FeedbackReader(ABC):
    @abstractmethod
    def counts(self, since: datetime, consent_only: bool) -> FeedbackCounts:
        """since 뒤에 남기거나 고친 평가의 좋아요·아쉬워요 수와 이유별 수. consent_only면 동의한 프로젝트만."""

    @abstractmethod
    def recent(self, since: datetime, limit: int, consent_only: bool) -> list[FeedbackRow]:
        """since 뒤의 평가를 최근 고친 것부터 limit개. consent_only면 동의한 프로젝트만."""
