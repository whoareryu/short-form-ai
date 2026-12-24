"""core의 access_logs에서 요청이 많은 IP 해시를 읽는 포트. 원 IP는 저장돼 있지 않다."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.admin.app.dtos.resource_dtos import IpCount


class TopIpReader(ABC):
    @abstractmethod
    def top_ips(self, since: datetime, limit: int) -> list[IpCount]:
        """since 뒤 요청 수가 많은 (ip_hash, ip_prefix) limit개, 많은 것부터. 둘 다 없는 줄은 뺀다."""
