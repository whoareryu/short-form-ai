from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from apps.editing.adapter.outbound.repositories.sqlalchemy_job_repository import SqlAlchemyJobRepository
from apps.editing.domain.entities.job import Job
from apps.editing.domain.value_objects.statuses import JobKind
from core.matrix.grid_oracle_database_manager import get_session
from main import app


def test_health_returns_ok_and_last_worker_claim(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    try:
        body = TestClient(app).get("/health").json()
        assert body["status"] == "ok" and set(body) == {"status", "worker_last_claimed_at"}  # 작업자 id 등은 없다

        late = datetime(2099, 1, 1, tzinfo=UTC)  # 다른 테스트 행보다 늦게
        job = Job.enqueue(job_id=uuid4(), project_id=uuid4(), kind=JobKind.PREPROCESS, payload={}, max_attempts=1,
                          now=late)
        job.claim("w1", late, 60)
        SqlAlchemyJobRepository(db_session).add(job)
        response = TestClient(app).get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "worker_last_claimed_at": "2099-01-01T00:00:00Z"}
    finally:
        app.dependency_overrides.clear()
