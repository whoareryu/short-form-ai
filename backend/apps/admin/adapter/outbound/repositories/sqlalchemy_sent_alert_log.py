"""보낸 알림 기록 저장소. commit은 부르는 쪽이 한다."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.orms.sent_alert_orm import AdminSentAlertOrm
from apps.admin.app.ports.output.sent_alert_log import SentAlertLog


class SqlAlchemySentAlertLog(SentAlertLog):
    def __init__(self, session: Session) -> None:
        self._session = session

    def sent_since(self, since: datetime) -> set[tuple[str, str]]:
        rows = self._session.execute(
            select(AdminSentAlertOrm.rule, AdminSentAlertOrm.key).where(AdminSentAlertOrm.sent_at >= since)
        )
        return {(rule, key) for rule, key in rows}

    def add(self, rule: str, key: str, at: datetime) -> None:
        self._session.add(AdminSentAlertOrm(id=uuid4(), rule=rule, key=key, sent_at=at))

    def delete_before(self, before: datetime) -> int:
        return self._session.execute(delete(AdminSentAlertOrm).where(AdminSentAlertOrm.sent_at < before)).rowcount
