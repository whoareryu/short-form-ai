"""editing API 테스트 fixture."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from apps.editing.dependencies.editing_dependencies import (
    get_clock,
    get_editing_settings,
    get_object_storage,
    get_worker_token,
)
from core.matrix.grid_oracle_database_manager import get_session
from core.matrix.grid_zion_session_manager import SESSION_COOKIE, create_session
from main import app
from tests.pure.editing.fakes import SETTINGS, FakeMultipartStorage, FixedClock

WORKER_TOKEN = "test-worker-token"
AUTH = {"X-Worker-Token": WORKER_TOKEN}
PROJECTS = "/api/v1/projects"
JOBS = "/api/v1/internal/jobs"


@pytest.fixture
def storage() -> FakeMultipartStorage:
    return FakeMultipartStorage()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2026, 1, 1, tzinfo=UTC))


@pytest.fixture
def overrides(storage, clock):
    """시스템 경계만 바꾼다. 테스트가 끝나면 모두 되돌린다."""
    app.dependency_overrides.update({
        get_object_storage: lambda: storage,
        get_clock: lambda: clock,
        get_editing_settings: lambda: SETTINGS,
        get_worker_token: lambda: WORKER_TOKEN,
    })
    yield app.dependency_overrides
    app.dependency_overrides.clear()


OWNER = UUID("00000000-0000-4000-8000-0000000000aa")


def login(client: TestClient, db_session, user_id: UUID) -> None:
    """실제 세션을 만들어 쿠키로 붙인다."""
    client.cookies.set(SESSION_COOKIE, create_session(db_session, user_id, datetime.now(UTC)))


@pytest.fixture
def anonymous(overrides, db_session) -> TestClient:
    """로그인하지 않은 클라이언트. 요청마다 테스트가 끝나면 되돌리는 db_session을 쓴다."""
    overrides[get_session] = lambda: db_session
    return TestClient(app)


@pytest.fixture
def client(anonymous, db_session) -> TestClient:
    """OWNER로 로그인한 클라이언트."""
    login(anonymous, db_session, OWNER)
    return anonymous


def create_uploaded_project(client: TestClient, storage: FakeMultipartStorage, size: int = 100) -> str:
    """프로젝트를 만들고 업로드를 마쳐 preprocessing 상태로 둔다."""
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": size})
    assert res.status_code == 201, res.text
    project_id = res.json()["project"]["id"]
    storage.sizes[f"projects/{project_id}/source"] = size
    res = client.post(f"{PROJECTS}/{project_id}/upload-complete")
    assert res.status_code == 200, res.text
    return project_id


def claim(client: TestClient, worker_id: str = "w1", **body) -> dict:
    res = client.post(f"{JOBS}/claim", json={"worker_id": worker_id, **body}, headers=AUTH)
    assert res.status_code == 200, res.text
    return res.json()


def put_artifacts(storage: FakeMultipartStorage, job: dict, result: dict) -> None:
    """작업자가 결과에 적은 썸네일·출력 영상을 저장소에 올린 것처럼 둔다."""
    names = [p["thumbnail_name"] for p in result.get("persons", [])]
    names += [t["thumbnail_name"] for p in result.get("persons", []) for t in p.get("tracks") or [] if t["thumbnail_name"]]
    names += [o["output_name"] for o in result.get("outputs", [])]
    for name in names:
        storage.sizes[f"projects/{job['project_id']}/artifacts/{name}"] = 1


def tracked_persons_result() -> dict:
    """트랙 목록이 있는 preprocess 결과. p1: t1, t2(썸네일), t3(얼굴 없음) / p2: t4."""
    def tr(tid: str, thumb: bool = True) -> dict:
        return {"track_id": tid, "thumbnail_name": f"tracks/{tid}.jpg" if thumb else None}

    return {"media_kind": "speech", "persons": [
        {"person_id": "p1", "thumbnail_name": "persons/p1.jpg", "tracks": [tr("t1"), tr("t2"), tr("t3", False)]},
        {"person_id": "p2", "thumbnail_name": "persons/p2.jpg", "tracks": [tr("t4")]},
    ]}


def complete(client: TestClient, storage: FakeMultipartStorage, job: dict, result: dict, worker_id: str = "w1") -> None:
    put_artifacts(storage, job, result)
    res = client.post(f"{JOBS}/{job['job_id']}/complete", json={"worker_id": worker_id, "result": result},
                      headers=AUTH)
    assert res.status_code == 204, res.text
