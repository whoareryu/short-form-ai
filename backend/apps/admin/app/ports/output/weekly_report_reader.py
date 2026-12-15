"""devlog 주간 보고(weekly-*.json)를 읽는 포트."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.insight_dtos import WeeklyReport


class WeeklyReportReader(ABC):
    @abstractmethod
    def latest(self, limit: int) -> list[WeeklyReport] | None:
        """최근 주부터 limit개. 보고 폴더가 연결되지 않았으면 None."""
