"""숏폼 평가 집계 API. editing_short_feedback을 실제 마이그레이션 뒤 스키마로 읽는다."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from tests.integration.admin.test_admin_access import ADMIN, admins, auth, client, users  # noqa: F401  fixture

NOW = datetime.now(UTC)


def add_feedback(db_session, rating: str, reasons: list[str], at: datetime, note: str | None = None,
                 consent: bool = False) -> str:
    project_id = uuid4()
    db_session.execute(text(
        "INSERT INTO editing_projects (id, owner_id, filename, content_type, size_bytes, status, persons, "
        "protagonist_person_ids, blur_enabled, transcript, shorts, retry_count, created_at, updated_at, "
        "training_consent, training_consent_at) "
        "VALUES (:id, :owner, 'a.mp4', 'video/mp4', 1, 'done', '[]', '[]', false, '[]', '[]', 0, :at, :at, "
        ":consent, CASE WHEN :consent THEN CAST(:at AS timestamptz) END)"),
        {"id": project_id, "owner": uuid4(), "at": at, "consent": consent})
    db_session.execute(text(
        "INSERT INTO editing_short_feedback (project_id, short_id, rating, reasons, note, output_name, "
        "rendered_at, created_at, updated_at) VALUES (:p, 'sh1', :r, CAST(:reasons AS jsonb), :note, "
        "'shorts/sh1.mp4', :at, :at, :at)"),
        {"p": project_id, "r": rating, "reasons": str(reasons).replace("'", '"'), "note": note, "at": at})
    return str(project_id)


@pytest.fixture
def feedback(db_session):
    add_feedback(db_session, "good", [], NOW - timedelta(minutes=3))
    add_feedback(db_session, "good", [], NOW - timedelta(minutes=2))
    add_feedback(db_session, "bad", ["bad_cut", "boring"], NOW - timedelta(minutes=1), note="컷이 튀어요",
                 consent=True)
    latest = add_feedback(db_session, "bad", ["boring"], NOW)
    add_feedback(db_session, "bad", ["other"], NOW - timedelta(days=40))  # 30일 밖
    db_session.flush()
    return latest


def test_feedback_report(client, auth, admins, feedback):
    res = client.get(f"{ADMIN}/feedback", params={"range": "7d"}, headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["range"], body["total"], body["good"], body["bad"], body["good_ratio"]) == ("7d", 4, 2, 2, 0.5)
    assert body["reasons"] == [{"reason": "boring", "count": 2}, {"reason": "bad_cut", "count": 1}]
    recent = body["recent"]
    assert [r["rating"] for r in recent] == ["bad", "bad", "good", "good"]  # 최근 것부터
    assert recent[0]["project_id"] == feedback and recent[0]["short_id"] == "sh1"
    assert recent[1]["reasons"] == ["bad_cut", "boring"] and recent[1]["note"] == "컷이 튀어요"
    assert [r["training_consent"] for r in recent] == [False, True, False, False]
    assert body["consent_only"] is False


def test_feedback_report_consent_only(client, auth, admins, feedback):
    res = client.get(f"{ADMIN}/feedback", params={"range": "7d", "consent_only": "true"}, headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["consent_only"], body["total"], body["good"], body["bad"]) == (True, 1, 0, 1)
    assert body["reasons"] == [{"reason": "bad_cut", "count": 1}, {"reason": "boring", "count": 1}]
    assert [r["note"] for r in body["recent"]] == ["컷이 튀어요"]


def test_feedback_report_default_range_and_validation(client, auth, admins):
    assert client.get(f"{ADMIN}/feedback", headers=auth("admin")).json()["range"] == "7d"
    assert client.get(f"{ADMIN}/feedback", params={"range": "1y"}, headers=auth("admin")).status_code == 422
