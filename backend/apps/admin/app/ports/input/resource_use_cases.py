"""리소스·할당량 유스케이스 인터페이스."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.resource_dtos import ResourcesReport


class GetResources(ABC):
    @abstractmethod
    def execute(self) -> ResourcesReport:
        """서버·작업자·대기열·저장소·할당량·IP 요청 수를 지금 읽는다. 항목마다 따로 실패한다."""
