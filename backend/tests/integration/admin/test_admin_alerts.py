"""관리자 슬랙 알림의 연결(docs/design/admin-dashboard.md 5장 끝, 6.6 6번).

보낸 기록 테이블(admin_alerts_sent)과 7일 정리, 웹훅 어댑터(네트워크 대신 httpx.MockTransport),
타이머가 부르는 명령 진입점. 실제 웹훅은 부르지 않는다.
"""

import json
import secrets
from datetime import UTC, datetime, timedelta

import httpx
import pytest

import scripts.send_admin_alerts as command
from apps.admin.adapter.outbound.notify.slack_webhook_sender import SlackWebhookSender
from apps.admin.adapter.outbound.repositories.sqlalchemy_sent_alert_log import SqlAlchemySentAlertLog
from apps.admin.app.dtos.alert_dtos import AlertRun
from apps.admin.domain.errors import AlertSendFailed
from core.matrix.grid_keymaker_secret_manager import get_settings

NOW = datetime(2027, 1, 10, tzinfo=UTC)
WEBHOOK = "https://hooks.slack.invalid/services/T000/B000/secret-token"


def test_sent_alert_log_reads_recent_and_prunes_after_7_days(db_session):
    log, key = SqlAlchemySentAlertLog(db_session), secrets.token_hex(16)
    log.add("R5", key, NOW - timedelta(days=7, seconds=1))
    log.add("R4", key, NOW - timedelta(hours=1))
    db_session.flush()
    assert ("R4", key) in log.sent_since(NOW - timedelta(hours=6))
    assert ("R5", key) not in log.sent_since(NOW - timedelta(hours=6))
    assert log.delete_before(NOW - timedelta(days=7)) >= 1
    assert ("R5", key) not in log.sent_since(NOW - timedelta(days=30))
    assert ("R4", key) in log.sent_since(NOW - timedelta(days=30))


def sender(handle) -> SlackWebhookSender:
    return SlackWebhookSender(WEBHOOK, httpx.Client(transport=httpx.MockTransport(handle)))


def test_webhook_sender_posts_text_json():
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), json.loads(request.content)))
        return httpx.Response(200, text="ok")

    sender(handle).send("안녕")
    assert seen == [("POST", WEBHOOK, {"text": "안녕"})]


@pytest.mark.parametrize("handle", [
    lambda request: httpx.Response(500, text="err"),
    lambda request: (_ for _ in ()).throw(httpx.ConnectError("boom", request=request)),
])
def test_webhook_failure_raises_without_the_url(handle):
    with pytest.raises(AlertSendFailed) as caught:
        sender(handle).send("안녕")
    assert "secret-token" not in str(caught.value) and "hooks.slack" not in str(caught.value)


def settings_with(webhook: str):
    return get_settings().model_copy(update={"admin_alert_webhook": webhook})


def test_command_does_nothing_without_webhook(monkeypatch, capsys):
    from pydantic import SecretStr

    monkeypatch.setattr(command, "get_settings", lambda: settings_with(SecretStr("")))
    monkeypatch.setattr(command, "send_security_alerts", lambda *a: pytest.fail("웹훅이 비면 부르지 않는다"))
    assert command.main() == 0
    assert "ADMIN_ALERT_WEBHOOK" in capsys.readouterr().out


class _Fake:
    def __init__(self, fail: bool) -> None:
        self.fail = fail

    def execute(self) -> AlertRun:
        if self.fail:
            raise AlertSendFailed("웹훅 응답 500")
        return AlertRun(sent=1, skipped=2, pruned=3)


@pytest.mark.parametrize(("fail", "code"), [(False, 0), (True, 1)])
def test_command_runs_use_case_and_exits_1_on_send_failure(monkeypatch, capsys, migrated_database, fail, code):
    from pydantic import SecretStr

    calls = []
    monkeypatch.setattr(command, "get_settings", lambda: settings_with(SecretStr(WEBHOOK)))
    monkeypatch.setattr(command, "send_security_alerts",
                        lambda session, webhook: calls.append(webhook) or _Fake(fail))
    assert command.main() == code
    assert calls == [WEBHOOK]
    out = capsys.readouterr()
    assert "secret-token" not in out.out + out.err


def test_assembled_use_case_reads_access_logs_and_records_once(db_session, monkeypatch):
    """조립된 유스케이스가 실제 access_logs를 읽어 R5를 한 번 보내고, 바로 다시 돌면 건너뛴다."""
    from uuid import uuid4

    import apps.admin.dependencies.admin_dependencies as deps
    from core.matrix.grid_operator_access_log_manager import AccessLogOrm

    texts: list[str] = []

    class Capture:
        def __init__(self, url: str) -> None:
            assert url == WEBHOOK

        def send(self, text: str) -> None:
            texts.append(text)

    ip_hash, prefix = secrets.token_hex(16), "192.0.2.0/24"
    db_session.add(AccessLogOrm(id=uuid4(), at=datetime.now(UTC) - timedelta(minutes=1), method="GET",
                                path="/api/v1/admin/users", route="/api/v1/admin/users", status=403, duration_ms=2,
                                ip_hash=ip_hash, ip_prefix=prefix, country="KR", ua="Mozilla/5.0", user_id=None,
                                event=None, detail=None, referrer_host=None, source="api"))
    db_session.flush()
    monkeypatch.setattr(deps, "SlackWebhookSender", Capture)

    first = deps.send_security_alerts(db_session, WEBHOOK).execute()
    assert first.sent >= 1
    mine = [t for t in texts if prefix in t]
    assert len(mine) == 1 and ip_hash not in mine[0] and "/admin/security" in mine[0]
    assert ("R5", ip_hash) in SqlAlchemySentAlertLog(db_session).sent_since(datetime.now(UTC) - timedelta(minutes=5))

    texts.clear()
    deps.send_security_alerts(db_session, WEBHOOK).execute()
    assert not any(prefix in t for t in texts)
