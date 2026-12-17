"""숏폼 평가 집계 유스케이스 인터페이스."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.feedback_dtos import FeedbackReport


class GetFeedbackReport(ABC):
    @abstractmethod
    def execute(self, period: str, consent_only: bool = False) -> FeedbackReport:
        """기간(today·7d·30d) 안 평가의 좋아요 비율, 이유별 수, 최근 목록. consent_only면 AI 개선에 동의한 프로젝트만."""
