"""숏폼 평가 집계 유스케이스 구현."""

from apps.admin.app.dtos.feedback_dtos import FeedbackReport
from apps.admin.app.ports.input.feedback_use_cases import GetFeedbackReport
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.feedback_reader import FeedbackReader
from apps.admin.domain.value_objects.report_range import ReportRange

RECENT_LIMIT = 50


class GetFeedbackReportService(GetFeedbackReport):
    def __init__(self, feedback: FeedbackReader, clock: Clock) -> None:
        self._feedback = feedback
        self._clock = clock

    def execute(self, period: str, consent_only: bool = False) -> FeedbackReport:
        since = ReportRange(period).since(self._clock.now())
        counts = self._feedback.counts(since, consent_only)
        total = counts.good + counts.bad
        return FeedbackReport(
            range=period, since=since, consent_only=consent_only, total=total, good=counts.good, bad=counts.bad,
            good_ratio=round(counts.good / total, 4) if total else None,
            reasons=counts.reasons, recent=self._feedback.recent(since, RECENT_LIMIT, consent_only),
        )
