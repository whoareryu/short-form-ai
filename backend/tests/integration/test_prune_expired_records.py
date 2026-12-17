"""보관 기간이 지난 기록 정리. 백업 스크립트가 백업 뒤에 부른다.

방문 로그 90일(docs/design/admin-dashboard.md 4.4), 만료된 로그인 세션, 관리자 열람 기록 730일(설계 2.4), 평가 메모 90일(결정 2026-12-17).
"""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from scripts.prune_expired_records import (
    prune_access_logs,
    prune_admin_audit_logs,
    prune_expired_sessions,
    prune_feedback_notes,
    run,
)

BACKEND = Path(__file__).resolve().parents[2]
NOW = datetime(2027, 3, 31, tzinfo=UTC)


def _add(db_session, at: datetime) -> None:
    db_session.execute(text(
        "INSERT INTO access_logs (id, at, method, path, status, duration_ms, source) "
        "VALUES (:id, :at, 'GET', '/prune-test', 200, 1, 'api')"
    ), {"id": uuid4(), "at": at})


def test_deletes_only_rows_older_than_90_days(db_session):
    _add(db_session, NOW - timedelta(days=90, seconds=1))
    _add(db_session, NOW - timedelta(days=89, hours=23))
    assert prune_access_logs(db_session, NOW) >= 1
    left = db_session.scalars(text("SELECT at FROM access_logs WHERE path = '/prune-test'")).all()
    assert left == [NOW - timedelta(days=89, hours=23)]


def _add_session(db_session, token_hash: str, expires_at: datetime) -> None:
    db_session.execute(text(
        "INSERT INTO auth_sessions (token_hash, user_id, created_at, expires_at) VALUES (:t, :u, :c, :e)"
    ), {"t": token_hash, "u": uuid4(), "c": expires_at - timedelta(days=30), "e": expires_at})


def test_deletes_only_expired_sessions(db_session):
    """user_id_for는 expires_at > now만 받으므로 expires_at <= now인 행은 다시 쓰이지 않는다."""
    _add_session(db_session, "p" * 64, NOW - timedelta(seconds=1))
    _add_session(db_session, "q" * 64, NOW)
    _add_session(db_session, "r" * 64, NOW + timedelta(seconds=1))
    assert prune_expired_sessions(db_session, NOW) >= 2
    left = db_session.scalars(text("SELECT token_hash FROM auth_sessions WHERE token_hash IN (:p, :q, :r)"),
                              {"p": "p" * 64, "q": "q" * 64, "r": "r" * 64}).all()
    assert left == ["r" * 64]


def _add_audit(db_session, at: datetime, path: str) -> None:
    db_session.execute(text(
        "INSERT INTO admin_audit_logs (id, at, actor_user_id, action, path, status) "
        "VALUES (:id, :at, :actor, 'view', :path, 200)"
    ), {"id": uuid4(), "at": at, "actor": uuid4(), "path": path})


def test_deletes_only_audit_logs_older_than_730_days(db_session):
    _add_audit(db_session, NOW - timedelta(days=730, seconds=1), "/prune-audit-old")
    _add_audit(db_session, NOW - timedelta(days=729, hours=23), "/prune-audit-new")
    assert prune_admin_audit_logs(db_session, NOW) >= 1
    left = db_session.scalars(text("SELECT path FROM admin_audit_logs WHERE path LIKE '/prune-audit-%'")).all()
    assert left == ["/prune-audit-new"]


def test_run_tries_every_step_and_reports_failure(capsys):
    done = []

    def fails(session, now):
        raise RuntimeError("DB 끊김")

    def counts(session, now):
        done.append(now)
        return 3

    steps = [("첫째", fails, "기준1"), ("둘째", counts, "기준2")]
    assert run(lambda: nullcontext(None), NOW, steps) == 1
    assert done == [NOW]
    out = capsys.readouterr()
    assert "둘째 정리: 3줄 지움(기준2)" in out.out
    assert "첫째 정리 실패" in out.err and "DB 끊김" in out.err


def test_run_returns_zero_when_all_steps_pass(capsys):
    steps = [("첫째", lambda s, n: 0, "기준1"), ("둘째", lambda s, n: 1, "기준2")]
    assert run(lambda: nullcontext(None), NOW, steps) == 0
    assert capsys.readouterr().out.count("정리:") == 2


def _add_feedback(db_session, short_id: str, note: str | None, updated_at: datetime, project_id) -> None:
    db_session.execute(text(
        "INSERT INTO editing_short_feedback (project_id, short_id, rating, reasons, note, output_name, "
        "rendered_at, created_at, updated_at) VALUES (:p, :s, 'bad', '[\"boring\"]', :note, 'shorts/x.mp4', "
        "NULL, :at, :at)"), {"p": project_id, "s": short_id, "note": note, "at": updated_at})


def test_clears_only_feedback_notes_older_than_90_days(db_session):
    """메모(자유 글)만 90일 뒤 지운다. 평가와 이유는 통계용으로 남는다(결정 2026-12-17)."""
    project_id = uuid4()
    db_session.execute(text(
        "INSERT INTO editing_projects (id, owner_id, filename, content_type, size_bytes, status, persons, "
        "protagonist_person_ids, blur_enabled, transcript, shorts, retry_count, created_at, updated_at) "
        "VALUES (:id, :owner, 'a.mp4', 'video/mp4', 1, 'done', '[]', '[]', false, '[]', '[]', 0, :at, :at)"),
        {"id": project_id, "owner": uuid4(), "at": NOW - timedelta(days=200)})
    _add_feedback(db_session, "old", "오래된 메모", NOW - timedelta(days=90, seconds=1), project_id)
    _add_feedback(db_session, "new", "새 메모", NOW - timedelta(days=89, hours=23), project_id)
    _add_feedback(db_session, "none", None, NOW - timedelta(days=200), project_id)
    assert prune_feedback_notes(db_session, NOW) == 1
    rows = db_session.execute(text(
        "SELECT short_id, rating, reasons, note FROM editing_short_feedback WHERE project_id = :p ORDER BY short_id"),
        {"p": project_id}).all()
    assert [tuple(r) for r in rows] == [("new", "bad", ["boring"], "새 메모"), ("none", "bad", ["boring"], None),
                                        ("old", "bad", ["boring"], None)]


@pytest.mark.parametrize("name", ["방문 로그", "만료된 로그인 세션", "관리자 열람 기록", "평가 메모"])
def test_default_steps_cover_all_records(name):
    from scripts.prune_expired_records import STEPS
    assert name in [label for label, _, _ in STEPS]


def test_backup_script_calls_prune_after_backup():
    script = (BACKEND / "scripts" / "backup_db.sh").read_text(encoding="utf-8")
    assert "python -m scripts.prune_expired_records" in script
    assert script.index("pg_dump") < script.index("scripts.prune_expired_records")
