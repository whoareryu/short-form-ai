"""실제 get_session commit 확인."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from core.matrix.grid_oracle_database_manager import get_session_factory
from main import app
from tests.integration.editing.conftest import PROJECTS


def test_created_project_is_committed(migrated_database, overrides):
    client = TestClient(app)
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    assert res.status_code == 201
    project_id = res.json()["project"]["id"]
    try:
        res = client.get(f"{PROJECTS}/{project_id}")
        assert res.status_code == 200 and res.json()["filename"] == "a.mp4"
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_jobs WHERE project_id = :id"), {"id": project_id})
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})
