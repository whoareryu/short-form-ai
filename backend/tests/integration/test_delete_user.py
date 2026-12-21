"""사람이 손으로 돌리는 회원 삭제(개인정보 보호법 제36조 삭제 요구). 기본은 지울 목록만 보여 준다."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from scripts.delete_user import run

NOW = datetime(2027, 3, 31, tzinfo=UTC)
EMAIL = "delete-me@example.com"


class FakePrefixes:
    """R2 대역. 접두어마다 객체 수를 갖고, 지운 접두어를 기록한다."""

    def __init__(self, objects: dict[str, int]) -> None:
        self.objects = dict(objects)
        self.deleted: list[str] = []

    def count(self, prefix: str) -> int:
        return self.objects.get(prefix, 0)

    def delete(self, prefix: str) -> int:
        self.deleted.append(prefix)
        return self.objects.pop(prefix, 0)


def _user(db, email: str, subject: str) -> UUID:
    user_id = uuid4()
    db.execute(text(
        "INSERT INTO identity_users (id, provider, provider_subject, email, name, nickname, nickname_key, "
        "created_at, last_login_at) VALUES (:id, 'google', :s, :e, '이름', NULL, NULL, :at, :at)"),
        {"id": user_id, "s": subject, "e": email, "at": NOW - timedelta(days=10)})
    return user_id


def _project(db, owner: UUID) -> UUID:
    project_id = uuid4()
    db.execute(text(
        "INSERT INTO editing_projects (id, owner_id, filename, content_type, size_bytes, status, persons, "
        "protagonist_person_ids, blur_enabled, transcript, shorts, retry_count, created_at, updated_at) "
        "VALUES (:id, :owner, 'a.mp4', 'video/mp4', 1, 'done', '[]', '[]', false, "
        "'[{\"text\": \"자막\"}]', '[]', 0, :at, :at)"), {"id": project_id, "owner": owner, "at": NOW})
    db.execute(text(
        "INSERT INTO editing_jobs (id, project_id, kind, status, payload, attempts, max_attempts, available_at, "
        "created_at, updated_at) VALUES (:id, :p, 'render', 'done', '{}', 1, 3, :at, :at, :at)"),
        {"id": uuid4(), "p": project_id, "at": NOW})
    db.execute(text(
        "INSERT INTO editing_short_feedback (project_id, short_id, rating, reasons, note, output_name, "
        "rendered_at, created_at, updated_at) VALUES (:p, 's1', 'good', '[]', '메모', 'shorts/x.mp4', NULL, "
        ":at, :at)"), {"p": project_id, "at": NOW})
    db.execute(text(
        "INSERT INTO editing_short_downloads (project_id, short_id, count, first_at, last_at) "
        "VALUES (:p, 's1', 1, :at, :at)"), {"p": project_id, "at": NOW})
    return project_id


def _seed(db) -> tuple[UUID, list[UUID], UUID, UUID]:
    user_id = _user(db, EMAIL, "delete-me")
    projects = [_project(db, user_id), _project(db, user_id)]
    for i in range(2):
        db.execute(text("INSERT INTO auth_sessions (token_hash, user_id, created_at, expires_at) "
                        "VALUES (:t, :u, :at, :exp)"),
                   {"t": f"{i}" * 64, "u": user_id, "at": NOW, "exp": NOW + timedelta(days=30)})
    db.execute(text("INSERT INTO access_logs (id, at, method, path, status, duration_ms, source, user_id) "
                    "VALUES (:id, :at, 'GET', '/delete-user-test', 200, 1, 'api', :u)"),
               {"id": uuid4(), "at": NOW, "u": user_id})
    db.execute(text("INSERT INTO admin_audit_logs (id, at, actor_user_id, action, path, status) "
                    "VALUES (:id, :at, :u, 'denied', '/delete-user-test', 403)"),
               {"id": uuid4(), "at": NOW, "u": user_id})
    other = _user(db, "keep@example.com", "keep-me")
    other_project = _project(db, other)
    return user_id, projects, other, other_project


def _owned(db, user_id: UUID, projects: list[UUID]) -> dict[str, int]:
    ids = {"u": user_id, "ps": projects}
    return {
        "identity_users": db.scalar(text("SELECT count(*) FROM identity_users WHERE id = :u"), ids),
        "auth_sessions": db.scalar(text("SELECT count(*) FROM auth_sessions WHERE user_id = :u"), ids),
        "editing_projects": db.scalar(text("SELECT count(*) FROM editing_projects WHERE owner_id = :u"), ids),
        "editing_jobs": db.scalar(text("SELECT count(*) FROM editing_jobs WHERE project_id = ANY(:ps)"), ids),
        "editing_short_feedback": db.scalar(
            text("SELECT count(*) FROM editing_short_feedback WHERE project_id = ANY(:ps)"), ids),
        "editing_short_downloads": db.scalar(
            text("SELECT count(*) FROM editing_short_downloads WHERE project_id = ANY(:ps)"), ids),
        "access_logs": db.scalar(text("SELECT count(*) FROM access_logs WHERE user_id = :u"), ids),
        "admin_audit_logs": db.scalar(text("SELECT count(*) FROM admin_audit_logs WHERE actor_user_id = :u"), ids),
    }


def _run(db, argv: list[str], storage: FakePrefixes) -> int:
    return run(argv, lambda: nullcontext(db), lambda: storage, NOW)


def test_dry_run_lists_rows_and_objects_without_deleting(db_session, capsys):
    user_id, projects, _, _ = _seed(db_session)
    storage = FakePrefixes({f"projects/{projects[0]}/": 3})
    assert _run(db_session, [EMAIL], storage) == 0
    out = capsys.readouterr().out
    assert str(user_id) in out
    assert "editing_projects: 2" in out and "editing_jobs: 2" in out and "auth_sessions: 2" in out
    assert "R2 객체: 3" in out
    assert "--yes" in out
    assert storage.deleted == []
    assert _owned(db_session, user_id, projects) == {
        "identity_users": 1, "auth_sessions": 2, "editing_projects": 2, "editing_jobs": 2,
        "editing_short_feedback": 2, "editing_short_downloads": 2, "access_logs": 1, "admin_audit_logs": 1}


def test_yes_deletes_owned_rows_and_objects_and_nulls_log_user_ids(db_session, capsys):
    user_id, projects, other, other_project = _seed(db_session)
    storage = FakePrefixes({f"projects/{projects[0]}/": 3, f"projects/{other_project}/": 5})
    assert _run(db_session, [EMAIL, "--yes"], storage) == 0
    assert set(_owned(db_session, user_id, projects).values()) == {0}
    assert sorted(storage.deleted) == sorted(f"projects/{p}/" for p in projects)
    assert storage.objects == {f"projects/{other_project}/": 5}
    # 보존할 기록은 행을 남기고 사용자만 끊는다
    assert db_session.scalar(text("SELECT count(*) FROM access_logs WHERE path = '/delete-user-test' "
                                  "AND user_id IS NULL")) == 1
    assert db_session.scalar(text("SELECT count(*) FROM admin_audit_logs WHERE path = '/delete-user-test' "
                                  "AND actor_user_id IS NULL")) == 1
    # 처리 결과는 감사 기록에 남는다
    action, target, actor, reason = db_session.execute(text(
        "SELECT action, target, actor_user_id, reason FROM admin_audit_logs WHERE target = :t"),
        {"t": f"user:{user_id}"}).one()
    assert (action, actor) == ("user_delete", None)
    assert "projects=2" in reason and "r2=3" in reason
    # 다른 사용자는 그대로
    assert db_session.scalar(text("SELECT count(*) FROM identity_users WHERE id = :u"), {"u": other}) == 1
    assert db_session.scalar(text("SELECT count(*) FROM editing_jobs WHERE project_id = :p"),
                             {"p": other_project}) == 1
    assert "삭제 완료" in capsys.readouterr().out


def test_accepts_user_id(db_session):
    user_id, projects, _, _ = _seed(db_session)
    assert _run(db_session, [str(user_id), "--yes"], FakePrefixes({})) == 0
    assert set(_owned(db_session, user_id, projects).values()) == {0}


def test_unknown_user_fails_without_touching_anything(db_session, capsys):
    storage = FakePrefixes({})
    assert _run(db_session, ["nobody@example.com", "--yes"], storage) == 1
    assert "찾지 못했다" in capsys.readouterr().err
    assert storage.deleted == []


def test_same_email_on_two_accounts_asks_for_user_id(db_session, capsys):
    first = _user(db_session, EMAIL, "first")
    second = _user(db_session, EMAIL.upper(), "second")
    assert _run(db_session, [EMAIL, "--yes"], FakePrefixes({})) == 2
    err = capsys.readouterr().err
    assert str(first) in err and str(second) in err
    assert db_session.scalar(text("SELECT count(*) FROM identity_users WHERE id IN (:a, :b)"),
                             {"a": first, "b": second}) == 2


def test_busy_job_stops_without_deleting(db_session, capsys):
    """처리 중 작업이 있으면 탈퇴 API와 같이 멈춘다(종료 코드 3). 작업이 끝난 뒤 다시 돌린다."""
    user_id, projects, _, _ = _seed(db_session)
    db_session.execute(text("UPDATE editing_jobs SET status = 'running' WHERE project_id = :p"), {"p": projects[0]})
    storage = FakePrefixes({f"projects/{projects[0]}/": 3})
    assert _run(db_session, [EMAIL, "--yes"], storage) == 3
    assert "끝난 뒤" in capsys.readouterr().err
    assert storage.deleted == []
    assert _owned(db_session, user_id, projects)["identity_users"] == 1
