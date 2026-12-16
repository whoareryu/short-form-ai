"""관리자 슬랙 알림 유스케이스 인터페이스."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.alert_dtos import AlertRun


class SendSecurityAlerts(ABC):
    @abstractmethod
    def execute(self) -> AlertRun:
        """최근 높음 등급 감지를 한 메시지로 보낸다(같은 규칙·키는 6시간에 한 번)."""
