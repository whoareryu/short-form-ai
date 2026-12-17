"""숏폼 평가 집계 유스케이스."""

from datetime import UTC, datetime
from uuid import uuid4

from apps.admin.app.dtos.feedback_dtos import FeedbackCounts, FeedbackRow
from apps.admin.app.ports.output.feedback_reader import FeedbackReader
from apps.admin.app.use_cases.feedback_use_cases import RECENT_LIMIT, GetFeedbackReportService
from apps.admin.domain.value_objects.report_range import ReportRange
from tests.pure.admin.test_admin_use_cases import NOW, FixedClock


class FakeFeedbackReader(FeedbackReader):
    def __init__(self, counts: FeedbackCounts, rows: list[FeedbackRow]) -> None:
        self._counts = counts
        self._rows = rows
        self.calls: list[tuple] = []

    def counts(self, since: datetime, consent_only: bool) -> FeedbackCounts:
        self.calls.append(("counts", since, consent_only))
        return self._counts

    def recent(self, since: datetime, limit: int, consent_only: bool) -> list[FeedbackRow]:
        self.calls.append(("recent", since, limit, consent_only))
        return self._rows


def test_feedback_report_ratio_and_reasons():
    row = FeedbackRow(project_id=uuid4(), short_id="sh1", rating="bad", reasons=["boring"], note="메모",
                      training_consent=True, updated_at=datetime(2026, 12, 15, tzinfo=UTC))
    reader = FakeFeedbackReader(FeedbackCounts(good=3, bad=1, reasons={"boring": 1, "bad_cut": 1}), [row])
    report = GetFeedbackReportService(reader, FixedClock()).execute("7d")
    since = ReportRange.DAYS_7.since(NOW)
    assert reader.calls == [("counts", since, False), ("recent", since, RECENT_LIMIT, False)]
    assert (report.range, report.since, report.total, report.good, report.bad) == ("7d", since, 4, 3, 1)
    assert report.good_ratio == 0.75
    assert report.reasons == {"boring": 1, "bad_cut": 1} and report.recent == [row]


def test_feedback_report_without_feedback_has_no_ratio():
    report = GetFeedbackReportService(FakeFeedbackReader(FeedbackCounts(good=0, bad=0, reasons={}), []),
                                      FixedClock()).execute("today")
    assert report.total == 0 and report.good_ratio is None


def test_feedback_report_consent_only_is_passed_to_reader():
    reader = FakeFeedbackReader(FeedbackCounts(good=0, bad=0, reasons={}), [])
    report = GetFeedbackReportService(reader, FixedClock()).execute("7d", consent_only=True)
    since = ReportRange.DAYS_7.since(NOW)
    assert reader.calls == [("counts", since, True), ("recent", since, RECENT_LIMIT, True)]
    assert report.consent_only is True
