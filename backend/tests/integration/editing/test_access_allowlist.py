"""개발 중 접근 제한(ALLOWED_EMAILS)이 편집 API에는 걸리고 작업자 API·상태 점검에는 걸리지 않는다."""

import pytest
from fastapi.testclient import TestClient

from core.matrix.grid_keymaker_secret_manager import get_settings
from tests.integration.editing.conftest import AUTH, JOBS, PROJECTS


@pytest.fixture(autouse=True)
def restricted(monkeypatch):
    monkeypatch.setattr(get_settings(), "allowed_emails", "other@example.com")


def test_user_outside_allowlist_is_403(client: TestClient):
    res = client.get(PROJECTS)
    assert res.status_code == 403 and res.json()["error"] == "access_restricted"


def test_anonymous_is_still_401(anonymous: TestClient):
    assert anonymous.get(PROJECTS).status_code == 401


def test_worker_api_and_health_are_not_restricted(anonymous: TestClient):
    assert anonymous.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers=AUTH).status_code in (200, 204)
    assert anonymous.get("/health").status_code == 200
