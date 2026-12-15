"""서비스 지표를 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.admin.app.dtos.insight_dtos import ServiceMetrics


class ServiceMetricsReader(ABC):
    @abstractmethod
    def read(self, since: datetime, now: datetime) -> ServiceMetrics:
        """since 이후에 만든 행으로 센다. 활성 사용자만 now 기준 7일."""
