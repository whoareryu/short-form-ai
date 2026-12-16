"""인사이트 유스케이스 구현."""

from apps.admin.app.dtos.insight_dtos import DailyCount, InsightRangeKey, ServiceInsights, WeeklyReports
from apps.admin.app.ports.input.insight_use_cases import GetServiceInsights, GetWeeklyReports
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.service_metrics_reader import ServiceMetricsReader
from apps.admin.app.ports.output.weekly_report_reader import WeeklyReportReader
from apps.admin.domain.value_objects.report_range import ReportRange

WEEKLY_REPORTS = 8  # 최근 8주(설계 3.2)


class GetServiceInsightsService(GetServiceInsights):
    def __init__(self, reader: ServiceMetricsReader, clock: Clock) -> None:
        self._reader = reader
        self._clock = clock

    def execute(self, range_key: InsightRangeKey) -> ServiceInsights:
        now = self._clock.now()
        period = ReportRange(range_key)
        since = period.since(now)
        metrics = self._reader.read(since, now)
        by_day = {d.day: d for d in metrics.daily}
        daily = [by_day.get(day, DailyCount(day=day)) for day in period.days_list(now)]  # 빈 날은 0으로 채운다
        closed = metrics.totals.done + metrics.totals.failed
        return ServiceInsights(
            **metrics.model_dump(exclude={"daily"}), daily=daily, range=range_key, since=since,
            completion_rate=metrics.totals.done / closed if closed else None,
        )


class GetWeeklyReportsService(GetWeeklyReports):
    def __init__(self, reader: WeeklyReportReader) -> None:
        self._reader = reader

    def execute(self) -> WeeklyReports:
        reports = self._reader.latest(WEEKLY_REPORTS)
        return WeeklyReports(connected=reports is not None, reports=reports or [])
