"""인스타 그래프 API 사용률 포트."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.resource_dtos import GraphUsage


class GraphUsageReader(ABC):
    @abstractmethod
    def usage(self) -> GraphUsage:
        """가벼운 호출 하나의 응답 헤더. 토큰이 없거나 거절되면 ResourceUnavailable(토큰 값은 넣지 않는다)."""
