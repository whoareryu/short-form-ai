"""실제 get_session commit 확인."""

from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.editing.domain.errors import StorageUnavailable
from core.matrix.grid_oracle_database_manager import get_session_factory
from main import app
from tests.integration.editing.conftest import AUTH, JOBS, PROJECTS, claim, create_uploaded_project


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


def test_heartbeat_lease_is_committed_when_storage_unavailable(migrated_database, overrides, storage, clock):
    """URL 발급이 실패해도 연장한 리스는 롤백되지 않는다."""
    client = TestClient(app)
    project_id = create_uploaded_project(client, storage)
    try:
        job = claim(client)
        clock.advance(30)

        def broken_presign_get(key, *, expires_seconds, download_filename=None):
            raise StorageUnavailable("저장소 오류")

        storage.presign_get = broken_presign_get
        res = client.post(f"{JOBS}/{job['job_id']}/heartbeat", json={"worker_id": "w1"}, headers=AUTH)
        assert res.status_code == 200 and res.json()["source_url"] is None
        assert res.json()["lease_expires_at"] > job["lease_expires_at"]
        with get_session_factory().begin() as session:
            saved = session.execute(text("SELECT lease_expires_at FROM editing_jobs WHERE id = :id"),
                                    {"id": job["job_id"]}).scalar_one()
        assert saved == datetime.fromisoformat(res.json()["lease_expires_at"])
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_jobs WHERE project_id = :id"), {"id": project_id})
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})
