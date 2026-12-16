"""방문·감지 유스케이스 인터페이스."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.visit_dtos import IpRequests, SecurityReport, VisitRangeKey, Visits


class GetVisits(ABC):
    @abstractmethod
    def execute(self, range_key: VisitRangeKey) -> Visits: ...


class GetSecurityReport(ABC):
    @abstractmethod
    def execute(self, hours: int) -> SecurityReport:
        """지난 hours시간의 감지 결과(R1~R6)."""


class GetIpRequests(ABC):
    @abstractmethod
    def execute(self, ip_hash: str) -> IpRequests:
        """그 ip_hash의 최근 요청 100건."""
