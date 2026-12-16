"""관리자 슬랙 알림 유스케이스(docs/design/admin-dashboard.md 5장 끝, 6.6 6번). 대역은 output port만."""

from datetime import datetime, timedelta

import pytest

from apps.admin.app.ports.output.alert_sender import AlertSender
from apps.admin.app.ports.output.sent_alert_log import SentAlertLog
from apps.admin.app.use_cases.alert_use_cases import SendSecurityAlertsService
from apps.admin.app.use_cases.visit_use_cases import MAX_SECURITY_EVENTS
from apps.admin.domain.errors import AlertSendFailed
from apps.admin.domain.value_objects.security_rules import AccessEvent
from tests.pure.admin.test_admin_use_cases import NOW, FixedClock
from tests.pure.admin.test_visit_use_cases import FakeAccessLogReader

IP = "c" * 32
OTHER = "d" * 32
PREFIX = "203.0.113.0/24"
ADMIN_URL = "https://cutpick.example/admin/security"


class FakeSentAlertLog(SentAlertLog):
    def __init__(self, sent: list[tuple[str, str, datetime]] | None = None) -> None:
        self.rows = list(sent or [])
        self.deleted_before: datetime | None = None

    def sent_since(self, since: datetime) -> set[tuple[str, str]]:
        return {(rule, key) for rule, key, at in self.rows if at >= since}

    def add(self, rule: str, key: str, at: datetime) -> None:
        self.rows.append((rule, key, at))

    def delete_before(self, before: datetime) -> int:
        self.deleted_before = before
        old = [r for r in self.rows if r[2] < before]
        self.rows = [r for r in self.rows if r[2] >= before]
        return len(old)


class FakeSender(AlertSender):
    def __init__(self, fail: bool = False) -> None:
        self.texts: list[str] = []
        self.fail = fail

    def send(self, text: str) -> None:
        if self.fail:
            raise AlertSendFailed("웹훅 응답 500")
        self.texts.append(text)


def admin_denied(minutes_ago: float, ip_hash: str | None = IP, prefix: str | None = PREFIX) -> AccessEvent:
    """R5(높음): 관리자 API에 403."""
    return AccessEvent(at=NOW - timedelta(minutes=minutes_ago), path="/api/v1/admin/users", route="/api/v1/admin/users",
                       status=403, ip_hash=ip_hash, ip_prefix=prefix, country="KR", ua="Mozilla/5.0")


def probe(minutes_ago: float) -> AccessEvent:
    """R3(나)(정보): 탐색 경로 한 번."""
    return AccessEvent(at=NOW - timedelta(minutes=minutes_ago), path="/.env", route=None, status=404,
                       ip_hash=OTHER, ip_prefix="198.51.100.0/24")


def run(events, sent=None, fail=False):
    reader, log, sender = FakeAccessLogReader(events), FakeSentAlertLog(sent), FakeSender(fail)
    service = SendSecurityAlertsService(reader, log, sender, FixedClock(), ADMIN_URL)
    return service, reader, log, sender


def test_sends_only_high_findings_and_records_them():
    service, reader, log, sender = run([admin_denied(5), probe(3)])
    result = service.execute()
    assert reader.calls == [("events", NOW - timedelta(hours=24), MAX_SECURITY_EVENTS)]  # 감지 창은 24시간, 상한은 화면과 같다
    assert result.sent == 1 and len(sender.texts) == 1
    assert "R5" in sender.texts[0] and "R3" not in sender.texts[0]
    assert log.rows == [("R5", IP, NOW)]


def test_skips_findings_whose_last_hit_is_older_than_30_minutes():
    service, _, log, sender = run([admin_denied(31)])
    assert service.execute().sent == 0
    assert sender.texts == [] and log.rows == []


def test_same_rule_and_key_is_sent_once_in_6_hours():
    service, _, log, sender = run([admin_denied(5)], sent=[("R5", IP, NOW - timedelta(hours=5, minutes=59))])
    result = service.execute()
    assert result.sent == 0 and result.skipped == 1
    assert sender.texts == [] and len(log.rows) == 1


def test_sends_again_after_6_hours():
    service, _, log, sender = run([admin_denied(5)], sent=[("R5", IP, NOW - timedelta(hours=6, seconds=1))])
    assert service.execute().sent == 1
    assert len(sender.texts) == 1 and log.rows[-1] == ("R5", IP, NOW)


def test_key_falls_back_to_ip_prefix_without_ip_hash():
    service, _, log, _ = run([admin_denied(5, ip_hash=None)])
    service.execute()
    assert log.rows == [("R5", PREFIX, NOW)]


def test_several_findings_go_in_one_message():
    service, _, log, sender = run([admin_denied(5), admin_denied(4, ip_hash=OTHER, prefix="198.51.100.0/24")])
    assert service.execute().sent == 2
    assert len(sender.texts) == 1
    assert {(r, k) for r, k, _ in log.rows} == {("R5", IP), ("R5", OTHER)}


def test_send_failure_records_nothing():
    service, _, log, _ = run([admin_denied(5)], fail=True)
    with pytest.raises(AlertSendFailed):
        service.execute()
    assert log.rows == []


def test_prunes_sent_records_older_than_7_days():
    old = ("R5", OTHER, NOW - timedelta(days=7, seconds=1))
    service, _, log, _ = run([], sent=[old])
    assert service.execute().pruned == 1
    assert log.deleted_before == NOW - timedelta(days=7) and log.rows == []


def test_message_has_no_raw_ip_email_or_full_hash():
    event = admin_denied(5)
    service, _, _, sender = run([event])
    service.execute()
    text = sender.texts[0]
    assert IP not in text and IP[:9] not in text  # 전체 ip_hash도, 앞 9자 넘게도 없다
    assert "@" not in text
    for part in ("R5", "관리자 API 접근 시도", "높음", PREFIX, "KR", "1회", "/api/v1/admin/users", ADMIN_URL,
                 "12-16 08:55"):  # 처음·마지막은 한국 시간
        assert part in text


def test_message_escapes_slack_control_characters_in_paths():
    event = AccessEvent(at=NOW - timedelta(minutes=5), path="/api/v1/admin/<https://evil|x>&", route=None,
                        status=401, ip_hash=IP, ip_prefix=PREFIX)
    service, _, _, sender = run([event])
    service.execute()
    assert "<https://evil" not in sender.texts[0] and "&lt;https://evil|x&gt;&amp;" in sender.texts[0]
