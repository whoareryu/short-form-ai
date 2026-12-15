"""LLM 비용 합계 API(docs/design/admin-dashboard.md 3.1). editing_jobs를 실제 마이그레이션 뒤 스키마로 읽는다."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.admin.domain.value_objects.report_range import SERVICE_TZ
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from tests.integration.admin.test_admin_access import ADMIN, admins, auth, client, users  # noqa: F401  fixture

NOW = datetime.now(UTC)


def add_job(db_session, kind: str, status: str, at: datetime, cost: float | None) -> None:
    db_session.add(JobOrm(id=uuid4(), project_id=uuid4(), kind=kind, status=status, payload={}, attempts=1,
                          max_attempts=3, worker_id="w1", lease_expires_at=None, last_error=None,
                          available_at=at, created_at=at, updated_at=at, claimed_at=at, llm_cost_usd=cost))


def kst_day(at: datetime) -> str:
    return at.astimezone(SERVICE_TZ).date().isoformat()


@pytest.fixture
def jobs(db_session):
    yesterday = NOW - timedelta(days=1)
    add_job(db_session, "plan", "succeeded", NOW, 0.1234)
    add_job(db_session, "plan", "succeeded", NOW, 0.02)
    add_job(db_session, "plan", "succeeded", NOW, None)  # 옛 작업자: 비용을 알리지 않음
    add_job(db_session, "render", "succeeded", NOW, 0)
    add_job(db_session, "compose", "succeeded", yesterday, 0.05)
    add_job(db_session, "plan", "failed", NOW, None)  # 실패한 작업은 세지 않는다
    add_job(db_session, "plan", "succeeded", NOW - timedelta(days=40), 9.0)  # 30일 밖
    db_session.flush()
    return yesterday


def test_llm_costs_by_day_and_kind(client, auth, admins, jobs):
    res = client.get(f"{ADMIN}/llm-costs", params={"range": "7d"}, headers=auth("admin"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["range"] == "7d" and body["total_usd"] == pytest.approx(0.1934)
    assert body["rows"] == [
        {"day": kst_day(jobs), "kind": "compose", "cost_usd": 0.05, "jobs": 1, "unreported_jobs": 0},
        {"day": kst_day(NOW), "kind": "plan", "cost_usd": pytest.approx(0.1434), "jobs": 3, "unreported_jobs": 1},
        {"day": kst_day(NOW), "kind": "render", "cost_usd": 0.0, "jobs": 1, "unreported_jobs": 0},
    ]
    since = datetime.fromisoformat(body["since"])
    assert since.astimezone(SERVICE_TZ).time().isoformat() == "00:00:00"  # 한국 자정부터


def test_llm_costs_today_and_default_range(client, auth, admins, jobs):
    today = client.get(f"{ADMIN}/llm-costs", params={"range": "today"}, headers=auth("admin")).json()
    assert {r["kind"] for r in today["rows"]} == {"plan", "render"}
    assert client.get(f"{ADMIN}/llm-costs", headers=auth("admin")).json()["range"] == "7d"


def test_llm_costs_rejects_unknown_range(client, auth, admins):
    assert client.get(f"{ADMIN}/llm-costs", params={"range": "1y"}, headers=auth("admin")).status_code == 422
