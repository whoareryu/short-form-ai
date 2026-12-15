"""인사이트 유스케이스 인터페이스."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.insight_dtos import InsightRangeKey, ServiceInsights, WeeklyReports


class GetServiceInsights(ABC):
    @abstractmethod
    def execute(self, range_key: InsightRangeKey) -> ServiceInsights: ...


class GetWeeklyReports(ABC):
    @abstractmethod
    def execute(self) -> WeeklyReports: ...
