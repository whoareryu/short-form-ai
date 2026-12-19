"""여행일지(사진만) 프로젝트 API 테스트와 위치 좌표를 저장·노출하지 않는다는 검사."""

import re
from uuid import uuid4

from core.matrix.grid_oracle_database_manager import Base
from main import app
from tests.integration.editing.conftest import AUTH, JOBS, PROJECTS, claim, complete, login

PHOTOS = [{"filename": f"p{i}.jpg", "content_type": "image/jpeg", "size_bytes": 10 + i} for i in range(1, 4)]
STORYBOARD = {
    "hook_title": "부산, 사흘의 기록",
    "scenes": [{"photo": n, "motion": "zoom_in", "caption": "바다 앞에서", "caption_at": "bottom", "seconds": 8.0}
               for n in (1, 2, 3, 1)],
    "end_card": {"title": "부산 여행", "cta": ""},
    "music": "calm",
}
_COORD = re.compile(r"lat|lon|gps|coord", re.IGNORECASE)


def test_여행일지를_만들고_clean_사진으로_완료까지_간다(client, storage):
    res = client.post(f"{PROJECTS}/travel", json={"prompt": "부산 여행", "photos": PHOTOS, "show_place": False})
    assert res.status_code == 201, res.text
    body = res.json()
    pid = body["project"]["id"]
    assert body["project"]["kind"] == "travel" and body["project"]["show_place"] is False
    assert body["project"]["blur_enabled"] is True
    assert [u["name"] for u in body["uploads"]] == ["inputs/1.jpg", "inputs/2.jpg", "inputs/3.jpg"]
    for i, u in enumerate(body["uploads"], start=1):
        storage.sizes[f"projects/{pid}/artifacts/{u['name']}"] = 10 + i
    assert client.post(f"{PROJECTS}/{pid}/upload-complete").json()["status"] == "planning"

    job = claim(client)
    assert job["kind"] == "compose"
    assert job["payload"]["mode"] == "travel" and job["payload"]["travel"] == {"show_place": False, "blur": True}
    # clean 사진 없이 끝내면 422
    res = client.post(f"{JOBS}/{job['job_id']}/complete",
                      json={"worker_id": "w1", "result": {"storyboard": STORYBOARD}}, headers=AUTH)
    assert res.status_code == 422, res.text
    for n in (1, 2, 3):
        storage.sizes[f"projects/{pid}/artifacts/clean/{n}.jpg"] = 1
    complete(client, storage, job, {"storyboard": STORYBOARD})  # 1.5 + 32 + 2.5 = 36초

    job = claim(client)
    assert job["kind"] == "promo_render" and job["payload"]["voice"] is False
    assert job["payload"]["photos"] == ["clean/1.jpg", "clean/2.jpg", "clean/3.jpg"]
    complete(client, storage, job, {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}]})
    project = client.get(f"{PROJECTS}/{pid}").json()
    assert project["kind"] == "travel" and project["status"] == "done" and project["show_place"] is False

    res = client.post(f"{PROJECTS}/{pid}/shorts/promo-1/hook-title", json={"hook_title": "새 제목"})
    assert res.status_code == 200
    job = claim(client)
    assert job["payload"]["photos"] == ["clean/1.jpg", "clean/2.jpg", "clean/3.jpg"]
    assert job["payload"]["voice"] is False and job["payload"]["storyboard"]["hook_title"] == "새 제목"


def test_create_travel_validation(client):
    def post(**body):
        return client.post(f"{PROJECTS}/travel", json={"prompt": "여행", "photos": PHOTOS, **body})

    assert post().json()["project"]["show_place"] is True  # 기본값
    assert post(photos=PHOTOS[:2]).status_code == 422
    assert post(photos=PHOTOS * 7).status_code == 422  # 21장
    assert post(photos=[{**p, "content_type": "image/heic"} for p in PHOTOS]).status_code == 422
    assert post(prompt="").status_code == 422
    assert post(prompt="가" * 501).status_code == 422
    assert post(lat=37.5).status_code == 422  # 모르는 키는 거부


def test_사진_홍보는_그대로_1_5장이고_mode를_보내지_않는다(client, storage):
    one = PHOTOS[:1]
    res = client.post(f"{PROJECTS}/photo", json={"prompt": "홍보", "photos": one})
    assert res.status_code == 201 and res.json()["project"]["kind"] == "photo"
    assert client.post(f"{PROJECTS}/photo", json={"prompt": "홍보", "photos": PHOTOS * 2}).status_code == 422
    pid = res.json()["project"]["id"]
    storage.sizes[f"projects/{pid}/artifacts/inputs/1.jpg"] = 11
    client.post(f"{PROJECTS}/{pid}/upload-complete")
    assert claim(client)["payload"] == {"prompt": "홍보", "photos": ["inputs/1.jpg"]}


def _keys(node, out: set[str]) -> set[str]:
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "properties" and isinstance(v, dict):
                out.update(v)
            _keys(v, out)
    elif isinstance(node, list):
        for v in node:
            _keys(v, out)
    return out


def test_no_coordinate_columns():
    """위치는 도시 이름만 다룬다. 좌표를 담을 DB 컬럼과 API 스키마 키가 없다."""
    columns = {f"{t.name}.{c.name}" for t in Base.metadata.tables.values() for c in t.columns}
    assert "editing_projects.show_place" in columns  # 비교가 비어서 통과하지 않게
    assert [c for c in columns if _COORD.search(c.split(".", 1)[1])] == []
    spec = app.openapi()
    assert "/api/v1/projects/diary" in spec["paths"]  # 영상 여행일지·브이로그 요청도 검사한다
    keys = _keys(spec, set())
    assert {"show_place", "items", "names"} <= keys
    assert [k for k in keys if _COORD.search(k)] == []


def test_other_users_travel_project_is_not_found(client, storage, db_session):
    res = client.post(f"{PROJECTS}/travel", json={"prompt": "부산 여행", "photos": PHOTOS})
    pid = res.json()["project"]["id"]
    login(client, db_session, uuid4())  # 다른 사용자로 바꾼다
    for res in (
        client.get(f"{PROJECTS}/{pid}"),
        client.post(f"{PROJECTS}/{pid}/upload-complete"),
        client.post(f"{PROJECTS}/{pid}/input-upload-urls", json={"names": ["inputs/1.jpg"]}),
        client.post(f"{PROJECTS}/{pid}/retry"),
    ):
        assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def test_travel_creation_limit_is_429(client, storage):
    from tests.pure.editing.fakes import SETTINGS

    for _ in range(SETTINGS.max_active_projects_per_user):
        pid = client.post(f"{PROJECTS}/travel", json={"prompt": "여행", "photos": PHOTOS}).json()["project"]["id"]
        for i in (1, 2, 3):
            storage.sizes[f"projects/{pid}/artifacts/inputs/{i}.jpg"] = 10 + i
        assert client.post(f"{PROJECTS}/{pid}/upload-complete").status_code == 200
    res = client.post(f"{PROJECTS}/travel", json={"prompt": "여행", "photos": PHOTOS})
    assert res.status_code == 429 and res.json()["error"] == "TooManyActiveProjects"
