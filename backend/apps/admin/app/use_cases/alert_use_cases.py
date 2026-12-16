"""관리자 슬랙 알림(docs/design/admin-dashboard.md 5장 끝, 6.6 6번). 타이머가 15분마다 부른다.

높음 등급만, 같은 규칙·같은 키(ip_hash, 없으면 ip_prefix)는 6시간에 한 번. 막지 않고 알리기만 한다.
메시지에는 IP 대역(ip_prefix)만 넣고 ip_hash·원문 IP·이메일은 넣지 않는다.
"""

from datetime import datetime, timedelta

from apps.admin.app.dtos.alert_dtos import AlertRun
from apps.admin.app.ports.input.alert_use_cases import SendSecurityAlerts
from apps.admin.app.ports.output.access_log_reader import AccessLogReader
from apps.admin.app.ports.output.alert_sender import AlertSender
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.sent_alert_log import SentAlertLog
from apps.admin.app.use_cases.visit_use_cases import MAX_SECURITY_EVENTS
from apps.admin.domain.value_objects.report_range import SERVICE_TZ
from apps.admin.domain.value_objects.security_rules import RULES, Finding, Level, detect

READ_WINDOW = timedelta(hours=24)  # 가장 긴 감지 창(R5 등 "한 번이라도"는 이 창 안을 하나로 묶는다)
RECENT = timedelta(minutes=30)  # 마지막 줄이 이 안인 감지만. 15분 타이머와 겹쳐 놓치지 않는다
REPEAT = timedelta(hours=6)
KEEP_SENT = timedelta(days=7)
_NAMES = {r.id: r.name for r in RULES}
_LEVEL_NAMES = {Level.HIGH: "높음", Level.WARNING: "경고", Level.INFO: "정보"}


def _key(f: Finding) -> str:
    return f.ip_hash or f.ip_prefix or ""


def _slack(text: str) -> str:
    """슬랙 mrkdwn 제어 문자를 이스케이프한다(경로는 접속자가 정한 값이라 링크를 꾸밀 수 있다)."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _kst(at: datetime) -> str:
    return at.astimezone(SERVICE_TZ).strftime("%m-%d %H:%M")


def alert_text(findings: list[Finding], admin_url: str) -> str:
    lines = [f"[CutPick 관리자] 높음 등급 접근 감지 {len(findings)}건"]
    for f in findings:
        lines += [
            f"• {f.rule} {_NAMES.get(f.rule, '')} · {_LEVEL_NAMES[f.level]}",
            f"  IP 대역 {_slack(f.ip_prefix or '알 수 없음')} · 국가 {_slack(f.country or '??')} · {f.count}회",
            f"  처음 {_kst(f.first_at)} · 마지막 {_kst(f.last_at)} (한국 시간)",
            f"  예시 경로 {_slack(', '.join(f.sample_paths))}",
        ]
    lines.append(f"관리자 화면: {admin_url}")
    return "\n".join(lines)


class SendSecurityAlertsService(SendSecurityAlerts):
    def __init__(self, reader: AccessLogReader, sent_log: SentAlertLog, sender: AlertSender, clock: Clock,
                 admin_url: str) -> None:
        self._reader = reader
        self._sent_log = sent_log
        self._sender = sender
        self._clock = clock
        self._admin_url = admin_url

    def execute(self) -> AlertRun:
        now = self._clock.now()
        pruned = self._sent_log.delete_before(now - KEEP_SENT)
        since = now - READ_WINDOW
        recent = [f for f in detect(self._reader.events_since(since, MAX_SECURITY_EVENTS), since)
                  if f.level == Level.HIGH and f.last_at >= now - RECENT and _key(f)]
        already = self._sent_log.sent_since(now - REPEAT)
        to_send: list[Finding] = []
        for f in recent:
            if (f.rule, _key(f)) not in already:
                already.add((f.rule, _key(f)))
                to_send.append(f)
        if to_send:
            self._sender.send(alert_text(to_send, self._admin_url))  # 실패하면 기록하지 않는다(다음 실행이 다시 보낸다)
            for f in to_send:
                self._sent_log.add(f.rule, _key(f), now)
        return AlertRun(sent=len(to_send), skipped=len(recent) - len(to_send), pruned=pruned)
