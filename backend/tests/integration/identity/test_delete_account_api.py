"""회원 탈퇴 API(DELETE /api/v1/auth/me). 확인 문구를 받고 계정·프로젝트·영상을 바로 지운다.

R2는 가짜 접두어 저장소로 바꾸고 DB·쿠키는 실제로 돈다. 삭제 순서·남기는 기록은 scripts/delete_user.py와 같다.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from core.matrix.grid_oracle_database_manager import get_session
from core.matrix.grid_smith_erasure_manager import get_account_erasers
from core.matrix.grid_zion_session_manager import SESSION_COOKIE, create_session
from main import app
from scripts.account_erasers import default_account_erasers
from tests.integration.test_delete_user import FakePrefixes

ME = "/api/v1/auth/me"
NOW = datetime.now(UTC)


def _user(db, subject: str) -> UUID:
    user_id = uuid4()
    db.execute(text(
        "INSERT INTO identity_users (id, provider, provider_subject, email, name, nickname, nickname_key, "
        "created_at, last_login_at) VALUES (:id, 'google', :s, :e, '이름', NULL, NULL, :at, :at)"),
        {"id": user_id, "s": subject, "e": f"{subject}@example.com", "at": NOW - timedelta(days=3)})
    return user_id


def _project(db, owner: UUID, job_status: str = "succeeded") -> UUID:
    project_id = uuid4()
    db.execute(text(
        "INSERT INTO editing_projects (id, owner_id, filename, content_type, size_bytes, status, persons, "
        "protagonist_person_ids, blur_enabled, transcript, shorts, retry_count, created_at, updated_at) "
        "VALUES (:id, :owner, 'a.mp4', 'video/mp4', 1, 'done', '[]', '[]', false, '[]', '[]', 0, :at, :at)"),
        {"id": project_id, "owner": owner, "at": NOW})
    db.execute(text(
        "INSERT INTO editing_jobs (id, project_id, kind, status, payload, attempts, max_attempts, available_at, "
        "created_at, updated_at) VALUES (:id, :p, 'render', :st, '{}', 1, 3, :at, :at, :at)"),
        {"id": uuid4(), "p": project_id, "st": job_status, "at": NOW})
    db.execute(text(
        "INSERT INTO editing_short_feedback (project_id, short_id, rating, reasons, note, output_name, "
        "rendered_at, created_at, updated_at) VALUES (:p, 's1', 'good', '[]', NULL, 'shorts/x.mp4', NULL, "
        ":at, :at)"), {"p": project_id, "at": NOW})
    return project_id


def _count(db, sql: str, **params) -> int:
    return db.scalar(text(sql), params)


@pytest.fixture
def storage():
    return FakePrefixes({})


@pytest.fixture
def client(db_session, storage):
    app.dependency_overrides.update({
        get_session: lambda: db_session,
        get_account_erasers: lambda: default_account_erasers(storage),
    })
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()


def _login(client: TestClient, db, user_id: UUID) -> None:
    client.cookies.set(SESSION_COOKIE, create_session(db, user_id, NOW))


def _delete(client: TestClient, confirm: str = "탈퇴"):
    return client.request("DELETE", ME, json={"confirm": confirm})


def test_withdraw_deletes_account_and_projects_and_clears_cookie(client, db_session, storage):
    user_id = _user(db_session, "leave")
    projects = [_project(db_session, user_id), _project(db_session, user_id)]
    other = _user(db_session, "stay")
    other_project = _project(db_session, other)
    storage.objects = {f"projects/{projects[0]}/": 4, f"projects/{other_project}/": 2}
    _login(client, db_session, user_id)

    res = _delete(client)

    assert res.status_code == 204
    cookie = res.headers["set-cookie"]
    assert SESSION_COOKIE in cookie and ("Max-Age=0" in cookie or "expires=" in cookie.lower())
    assert _count(db_session, "SELECT count(*) FROM identity_users WHERE id = :u", u=user_id) == 0
    assert _count(db_session, "SELECT count(*) FROM auth_sessions WHERE user_id = :u", u=user_id) == 0
    assert _count(db_session, "SELECT count(*) FROM editing_projects WHERE owner_id = :u", u=user_id) == 0
    assert _count(db_session, "SELECT count(*) FROM editing_jobs WHERE project_id = ANY(:ps)", ps=projects) == 0
    assert _count(db_session, "SELECT count(*) FROM editing_short_feedback WHERE project_id = ANY(:ps)",
                  ps=projects) == 0
    assert sorted(storage.deleted) == sorted(f"projects/{p}/" for p in projects)
    # 다른 사용자는 그대로
    assert storage.objects == {f"projects/{other_project}/": 2}
    assert _count(db_session, "SELECT count(*) FROM identity_users WHERE id = :u", u=other) == 1
    assert _count(db_session, "SELECT count(*) FROM editing_jobs WHERE project_id = :p", p=other_project) == 1
    # 감사 기록은 스크립트와 같은 형식, 경로만 API
    action, actor, path, reason = db_session.execute(text(
        "SELECT action, actor_user_id, path, reason FROM admin_audit_logs WHERE target = :t"),
        {"t": f"user:{user_id}"}).one()
    assert (action, actor, path) == ("user_delete", None, ME)
    assert "projects=2" in reason and "r2=4" in reason
    # 지운 뒤 같은 쿠키로는 로그인되지 않는다
    assert client.get(ME).status_code == 401


def test_wrong_confirm_phrase_keeps_everything(client, db_session, storage):
    user_id = _user(db_session, "typo")
    project = _project(db_session, user_id)
    _login(client, db_session, user_id)
    for body in ({"confirm": "탈퇴할게요"}, {}):
        assert client.request("DELETE", ME, json=body).status_code == 422
    assert _count(db_session, "SELECT count(*) FROM identity_users WHERE id = :u", u=user_id) == 1
    assert _count(db_session, "SELECT count(*) FROM editing_projects WHERE id = :p", p=project) == 1
    assert storage.deleted == []


@pytest.mark.parametrize("job_status", ["queued", "running"])
def test_busy_job_blocks_with_409(client, db_session, storage, job_status):
    user_id = _user(db_session, f"busy-{job_status}")
    project = _project(db_session, user_id, job_status)
    storage.objects = {f"projects/{project}/": 1}
    _login(client, db_session, user_id)

    res = _delete(client)

    assert res.status_code == 409 and res.json()["error"] == "AccountBusy"
    assert "끝난 뒤" in res.json()["detail"]
    assert _count(db_session, "SELECT count(*) FROM identity_users WHERE id = :u", u=user_id) == 1
    assert _count(db_session, "SELECT count(*) FROM editing_projects WHERE id = :p", p=project) == 1
    assert storage.deleted == []


def test_requires_login(client):
    assert _delete(client).status_code == 401
