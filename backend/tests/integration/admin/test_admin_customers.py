"""고객 정보·인사이트 API(설계 docs/design/admin-dashboard.md 2·3장).

email_masked: /users·상세 응답 어디에도 원문 이메일·이름·파일 이름·요청문이 없고, 원문 보기는 감사 로그 한 줄.
집계는 실제 마이그레이션 뒤 스키마에서 테이블 이름으로 읽으므로, 다른 BC의 열이 바뀌면 여기서 깨진다.
"""

from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.admin.adapter.outbound.files.file_weekly_report_reader import FileWeeklyReportReader
from apps.admin.app.use_cases import customer_use_cases
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.adapter.outbound.orms.project_orm import ProjectOrm
from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session, get_session_factory
from core.matrix.grid_zion_session_manager import AuthSessionOrm, create_session
from main import app

ADMIN = "/api/v1/admin"
NOW = datetime.now(UTC)
SECRET_EMAIL = "secret.person@example.com"
SECRET_NAME = "홍길동비밀"
SECRET_FILE = "회사기밀_원본.mp4"
SECRET_PROMPT = "비밀 홍보 요청문"


def add_user(db, *, email: str | None, name: str | None = None, nickname: str | None = None,
             created: datetime = NOW, login: datetime = NOW) -> UUID:
    user_id = uuid4()
    db.add(UserOrm(id=user_id, provider="kakao", provider_subject=f"sub-{user_id}", email=email, name=name,
                   nickname=nickname, created_at=created, last_login_at=login))
    db.flush()
    return user_id


def add_project(db, owner: UUID, *, kind="video", status="done", shorts=0, size=100, updated=NOW, created=NOW,
                failed_stage=None, failure_code=None, retry_count=0) -> UUID:
    project_id = uuid4()
    db.add(ProjectOrm(
        id=project_id, owner_id=owner, filename=SECRET_FILE, content_type="video/mp4", size_bytes=size,
        status=status, media_kind=None, persons=[], protagonist_person_ids=[], blur_enabled=False,
        reframe_enabled=True, transcript=[{"text": "비밀 자막"}], shorts=[{}] * shorts, end_card=None, kind=kind,
        prompt=SECRET_PROMPT, photos=[], failure_code=failure_code, failure_reason=None, failed_stage=failed_stage,
        retry_count=retry_count, rerender_failed_at=None, created_at=created, updated_at=updated,
    ))
    db.flush()
    return project_id


def add_job(db, *, kind="render", status="succeeded", attempts=1, created=NOW, wait=10, run=60) -> None:
    claimed = created + timedelta(seconds=wait)
    db.add(JobOrm(
        id=uuid4(), project_id=uuid4(), kind=kind, status=status, payload={}, attempts=attempts, max_attempts=3,
        worker_id=None, lease_expires_at=None, last_error=None, available_at=created, created_at=created,
        updated_at=claimed + timedelta(seconds=run), claimed_at=claimed,
    ))
    db.flush()


@pytest.fixture
def admin_id(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_emails", "boss@example.com")
    user_id = add_user(db_session, email="boss@example.com", login=NOW - timedelta(days=400),
                       created=NOW - timedelta(days=400))
    yield user_id
    with get_session_factory().begin() as session:  # 감사 로그는 따로 commit되므로 직접 지운다
        session.execute(text("DELETE FROM admin_audit_logs WHERE actor_user_id = :id"), {"id": user_id})


@pytest.fixture
def client(db_session, admin_id):
    app.dependency_overrides[get_session] = lambda: db_session
    token = create_session(db_session, admin_id, NOW)
    yield TestClient(app, headers={"Authorization": f"Bearer {token}"})
    app.dependency_overrides.clear()


def audit_rows(user_id: UUID) -> list[tuple]:
    with get_session_factory().begin() as session:
        rows = session.execute(text(
            "SELECT action, target, reason, status FROM admin_audit_logs WHERE actor_user_id = :id ORDER BY at"
        ), {"id": user_id})
        return [tuple(r) for r in rows]


def test_email_masked_and_stats(client, db_session):
    user = add_user(db_session, email=SECRET_EMAIL, name=SECRET_NAME, nickname="편집왕")
    add_project(db_session, user, shorts=3, size=1000, updated=NOW + timedelta(minutes=1))
    add_project(db_session, user, kind="photo", status="failed", shorts=2, size=500, failed_stage="compose")
    add_project(db_session, user, kind="video", status="rendering", size=5)
    db_session.add(AuthSessionOrm(token_hash="a" * 64, user_id=user, created_at=NOW, expires_at=NOW + timedelta(days=1)))
    db_session.add(AuthSessionOrm(token_hash="b" * 64, user_id=user, created_at=NOW, expires_at=NOW - timedelta(days=1)))
    db_session.flush()

    res = client.get(f"{ADMIN}/users")
    assert res.status_code == 200
    for secret in (SECRET_EMAIL, SECRET_NAME, SECRET_FILE, SECRET_PROMPT, "secret.person"):
        assert secret not in res.text
    row = next(item for item in res.json()["items"] if item["id"] == str(user))
    assert row["email_masked"] == "se***@example.com" and row["nickname"] == "편집왕"
    assert row["stats"] == {
        "projects": 3, "video_projects": 2, "photo_projects": 1, "done": 1, "failed": 1,
        "shorts": 3, "uploaded_bytes": 1505, "live_sessions": 1,  # 숏폼은 done만, 만료된 세션은 빼고 센다
    }
    assert row["last_active_at"] == (NOW + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")

    detail = client.get(f"{ADMIN}/users/{user}")
    assert detail.status_code == 200
    for secret in (SECRET_EMAIL, SECRET_NAME, SECRET_FILE, SECRET_PROMPT, "비밀 자막"):
        assert secret not in detail.text
    assert sorted(p["status"] for p in detail.json()["projects"]) == ["done", "failed", "rendering"]
    assert set(detail.json()["projects"][0]) == {"id", "kind", "status", "failed_stage", "created_at"}


def test_reveal_email_is_audited(client, db_session, admin_id):
    user = add_user(db_session, email=SECRET_EMAIL)
    res = client.post(f"{ADMIN}/users/{user}/email", json={"reason": "문의 회신"})
    assert res.status_code == 200 and res.json() == {"email": SECRET_EMAIL}
    assert res.headers["cache-control"] == "no-store"
    assert client.post(f"{ADMIN}/users/{user}/email").json() == {"email": SECRET_EMAIL}  # 사유는 선택
    missing = uuid4()
    assert client.post(f"{ADMIN}/users/{missing}/email").status_code == 404
    assert client.post(f"{ADMIN}/users/{user}/email", json={"reason": "x" * 101}).status_code == 422
    client.get(f"{ADMIN}/users/{user}")
    # at은 벽시계라 요청 순서를 보장하지 않는다(WSL에서 뒤로 점프). 순서 없이 줄과 개수를 비교한다
    assert Counter(audit_rows(admin_id)) == Counter([
        ("reveal_email", f"user:{user}", "문의 회신", 200),
        ("reveal_email", f"user:{user}", None, 200),
        ("reveal_email", f"user:{missing}", None, 404),  # 없는 사용자도 시도로 남긴다
        ("view", None, None, 422),  # 사유가 형식에 맞지 않으면 라우트에 닿지 않는다
        ("view", None, None, 200),
    ])


def test_pages_by_last_activity(client, db_session, monkeypatch):
    monkeypatch.setattr(customer_use_cases, "PAGE_SIZE", 2)
    newest = add_user(db_session, email=None, login=NOW + timedelta(days=3))
    middle = add_user(db_session, email=None, login=NOW + timedelta(days=1))
    add_project(db_session, middle, updated=NOW + timedelta(days=2))  # 프로젝트 갱신이 로그인보다 우선
    oldest = add_user(db_session, email=None, login=NOW - timedelta(days=1))
    first = client.get(f"{ADMIN}/users").json()
    assert [i["id"] for i in first["items"]] == [str(newest), str(middle)]
    second = client.get(f"{ADMIN}/users", params={"cursor": first["next_cursor"]}).json()
    assert [i["id"] for i in second["items"]][:1] == [str(oldest)]
    assert client.get(f"{ADMIN}/users", params={"cursor": "엉망"}).status_code == 422


def test_unknown_user_is_404(client):
    assert client.get(f"{ADMIN}/users/{uuid4()}").status_code == 404


def test_insights_counts(client, db_session):
    before = client.get(f"{ADMIN}/insights", params={"range": "7d"}).json()
    user = add_user(db_session, email=None, created=NOW - timedelta(hours=1))
    add_project(db_session, user, status="done", size=10)
    add_project(db_session, user, kind="photo", status="failed", failed_stage="compose", failure_code="job_failed",
                retry_count=2)
    add_project(db_session, user, created=NOW - timedelta(days=40))  # 기간 밖
    for wait, run in ((10, 60), (20, 120), (30, 180)):
        add_job(db_session, kind="zz_test", wait=wait, run=run)
    add_job(db_session, kind="zz_test", status="failed", attempts=3, wait=999, run=999)

    after = client.get(f"{ADMIN}/insights", params={"range": "7d"}).json()
    assert after["range"] == "7d" and len(after["daily"]) == 7
    assert after["signups"] - before["signups"] == 1
    assert after["active_users_7d"] - before["active_users_7d"] == 1
    delta = {k: after["totals"][k] - before["totals"][k] for k in after["totals"]}
    assert delta == {"projects": 2, "video_projects": 1, "photo_projects": 1, "done": 1, "failed": 1,
                     "uploaded_bytes": 110}
    assert sum(d["signups"] for d in after["daily"]) - sum(d["signups"] for d in before["daily"]) == 1
    def compose_failures(body):
        return sum(f["count"] for f in body["failures"] if (f["failed_stage"], f["failure_code"]) == ("compose", "job_failed"))
    assert compose_failures(after) - compose_failures(before) == 1
    retried = {r["retry_count"]: r["projects"] for r in after["retries"]}
    assert retried.get(2, 0) - {r["retry_count"]: r["projects"] for r in before["retries"]}.get(2, 0) == 1
    stage = next(j for j in after["jobs"] if j["kind"] == "zz_test")
    assert (stage["jobs"], stage["succeeded"], stage["failed"], stage["pending"], stage["retried"]) == (4, 3, 1, 0, 1)
    assert stage["wait_p50"] == 20 and stage["run_p50"] == 120  # 재시도된 작업의 대기·실패 작업의 처리는 빼고 센다
    assert client.get(f"{ADMIN}/insights", params={"range": "1y"}).status_code == 422


def test_travel_projects_count_as_photo(client, db_session):
    """여행일지(travel, travel_video)·브이로그(vlog)는 사진 계열이라 photo_projects에 센다. 화면 합계(영상 + 사진)가
    전체 수와 맞는다."""
    before = client.get(f"{ADMIN}/insights", params={"range": "7d"}).json()
    user = add_user(db_session, email=None, created=NOW - timedelta(hours=1))
    for kind in ("travel", "photo", "travel_video", "vlog"):
        add_project(db_session, user, kind=kind, status="done", size=10)
    db_session.flush()

    row = next(item for item in client.get(f"{ADMIN}/users").json()["items"] if item["id"] == str(user))
    assert (row["stats"]["projects"], row["stats"]["video_projects"], row["stats"]["photo_projects"]) == (4, 0, 4)
    after = client.get(f"{ADMIN}/insights", params={"range": "7d"}).json()
    assert after["totals"]["photo_projects"] - before["totals"]["photo_projects"] == 4

    def daily_photo(body):
        return sum(d["photo_projects"] for d in body["daily"])
    assert daily_photo(after) - daily_photo(before) == 4


def test_weekly_reports_not_connected_by_default(client):
    assert client.get(f"{ADMIN}/insights/weekly-reports").json() == {"connected": False, "reports": []}


def test_weekly_report_files(tmp_path):
    assert FileWeeklyReportReader("").latest(8) is None
    assert FileWeeklyReportReader(str(tmp_path / "없음")).latest(8) is None
    assert FileWeeklyReportReader(str(tmp_path)).latest(8) == []  # 연결됐지만 보고 없음
    for n in range(1, 11):
        (tmp_path / f"weekly-2026-W{n:02d}.json").write_text(
            '{"week": "2026-W%02d", "start": "a", "end": "b", "posts": 3, "linked": [{}, {}],'
            ' "baseline_views": 120.5, "suggest": {"format": "beforeafter", "hook": null}}' % n, encoding="utf-8")
    (tmp_path / "weekly-2026-W11.json").write_text("{깨짐", encoding="utf-8")
    (tmp_path / "daily-2026-12-15.md").write_text("무시", encoding="utf-8")
    reports = FileWeeklyReportReader(str(tmp_path)).latest(8)
    assert [r.week for r in reports] == [f"2026-W{n:02d}" for n in range(10, 2, -1)]  # 깨진 파일은 건너뛴다
    assert reports[0].linked == 2 and reports[0].suggest == {"format": "beforeafter", "hook": None}
