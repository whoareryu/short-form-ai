"""core의 access_logs를 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.admin.app.dtos.visit_dtos import IpRequest, VisitCounts
from apps.admin.domain.value_objects.security_rules import AccessEvent


class AccessLogReader(ABC):
    @abstractmethod
    def visit_counts(self, since: datetime, paths: int, referrers: int) -> VisitCounts:
        """since 뒤 한국 날짜별 비콘·API 수, 비콘 상위 경로 paths개, 상위 참조 도메인 referrers개, 국가별 비콘 수."""

    @abstractmethod
    def events_since(self, since: datetime, limit: int) -> list[AccessEvent]:
        """since 뒤 감지에 필요한 열만, 최근 limit줄을 시각순으로. ip_hash와 ip_prefix가 모두 없는 줄은 뺀다."""

    @abstractmethod
    def recent_by_ip(self, ip_hash: str, limit: int) -> list[IpRequest]:
        """그 ip_hash의 최근 요청 limit건, 최근 것부터."""
