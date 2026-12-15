"""인사이트 기간. 오늘·7일·30일 세 가지만(설계 3.1). 날짜 경계는 한국 시간 자정이다."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
RANGE_DAYS = {"today": 1, "7d": 7, "30d": 30}


def range_days(key: str, now: datetime) -> list[date]:
    """기간에 드는 한국 날짜(오래된 것부터). 오늘을 포함한다."""
    today = now.astimezone(KST).date()
    days = RANGE_DAYS[key]
    return [today - timedelta(days=days - 1 - i) for i in range(days)]


def range_start(key: str, now: datetime) -> datetime:
    """기간 첫날의 한국 시간 자정(timezone-aware)."""
    return datetime.combine(range_days(key, now)[0], time(), tzinfo=KST)
