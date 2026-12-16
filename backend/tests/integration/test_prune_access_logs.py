"""90일 넘은 방문 로그 정리(docs/design/admin-dashboard.md 4.4). 백업 스크립트가 백업 뒤에 부른다."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text

from scripts.prune_access_logs import prune_access_logs

BACKEND = Path(__file__).resolve().parents[2]


def _add(db_session, at: datetime) -> None:
    db_session.execute(text(
        "INSERT INTO access_logs (id, at, method, path, status, duration_ms, source) "
        "VALUES (:id, :at, 'GET', '/prune-test', 200, 1, 'api')"
    ), {"id": uuid4(), "at": at})


def test_deletes_only_rows_older_than_90_days(db_session):
    now = datetime(2027, 3, 31, tzinfo=UTC)
    _add(db_session, now - timedelta(days=90, seconds=1))
    _add(db_session, now - timedelta(days=89, hours=23))
    assert prune_access_logs(db_session, now) >= 1
    left = db_session.scalars(text("SELECT at FROM access_logs WHERE path = '/prune-test'")).all()
    assert left == [now - timedelta(days=89, hours=23)]


def test_backup_script_calls_prune_after_backup():
    script = (BACKEND / "scripts" / "backup_db.sh").read_text(encoding="utf-8")
    assert "python -m scripts.prune_access_logs" in script
    assert script.index("pg_dump") < script.index("scripts.prune_access_logs")
