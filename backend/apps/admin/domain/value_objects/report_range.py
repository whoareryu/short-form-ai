"""관리자 지표의 기간(오늘·7일·30일). 하루는 서비스 시간대(한국) 자정부터 센다."""

from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

SERVICE_TZ = ZoneInfo("Asia/Seoul")


class ReportRange(StrEnum):
    TODAY = "today"
    DAYS_7 = "7d"
    DAYS_30 = "30d"

    @property
    def days(self) -> int:
        return {"today": 1, "7d": 7, "30d": 30}[self.value]

    def days_list(self, now: datetime) -> list[date]:
        """기간에 드는 한국 날짜(오래된 것부터). 오늘을 포함한다."""
        today = now.astimezone(SERVICE_TZ).date()
        return [today - timedelta(days=self.days - 1 - i) for i in range(self.days)]

    def since(self, now: datetime) -> datetime:
        """기간의 시작: 오늘을 포함해 days일 전 한국 자정(timezone-aware)."""
        today = now.astimezone(SERVICE_TZ).date()
        return datetime.combine(today - timedelta(days=self.days - 1), time(), SERVICE_TZ)
