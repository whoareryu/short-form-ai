"""사진 프로젝트(홍보 영상) API 테스트."""

from tests.integration.editing.conftest import PROJECTS, claim, complete

PHOTOS = [{"filename": "a.jpg", "content_type": "image/jpeg", "size_bytes": 10},
          {"filename": "b.png", "content_type": "image/png", "size_bytes": 20}]
STORYBOARD = {
    "hook_title": "말차 라떼, 오늘부터",
    "scenes": [{"photo": n, "motion": "zoom_in", "caption": "직접 갈아", "caption_at": "bottom", "seconds": 4.0}
               for n in (1, 2, 1)],
    "end_card": {"title": "카페 소소", "cta": "지금 확인해 보세요"},
    "music": "bright",
}


def test_사진_프로젝트를_만들고_구성표로_완료까지_간다(client, storage):
    res = client.post(f"{PROJECTS}/photo", json={"prompt": "카페 소소 홍보", "photos": PHOTOS})
    assert res.status_code == 201, res.text
    body = res.json()
    pid = body["project"]["id"]
    assert body["project"]["kind"] == "photo" and body["project"]["prompt"] == "카페 소소 홍보"
    assert [u["name"] for u in body["uploads"]] == ["inputs/1.jpg", "inputs/2.png"]
    assert body["uploads"][0]["upload_url"] == f"https://fake/put/projects/{pid}/artifacts/inputs/1.jpg"
    assert body["uploads"][1]["upload_headers"] == {"Content-Type": "image/png"}

    storage.sizes[f"projects/{pid}/artifacts/inputs/1.jpg"] = 10
    assert client.post(f"{PROJECTS}/{pid}/upload-complete").status_code == 409  # 2번 사진이 아직 없다
    storage.sizes[f"projects/{pid}/artifacts/inputs/2.png"] = 20
    res = client.post(f"{PROJECTS}/{pid}/upload-complete")
    assert res.status_code == 200 and res.json()["status"] == "planning"

    job = claim(client)
    assert job["kind"] == "compose"
    assert job["payload"] == {"prompt": "카페 소소 홍보", "photos": ["inputs/1.jpg", "inputs/2.png"]}
    complete(client, storage, job, {"storyboard": STORYBOARD})

    job = claim(client)
    assert job["kind"] == "promo_render" and job["payload"]["storyboard"]["hook_title"] == "말차 라떼, 오늘부터"
    complete(client, storage, job, {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}]})

    project = client.get(f"{PROJECTS}/{pid}").json()
    assert project["kind"] == "photo" and project["status"] == "done"
    [short] = client.get(f"{PROJECTS}/{pid}/shorts").json()["shorts"]
    assert short["short_id"] == "promo-1" and short["end"] == 16.0 and short["download_url"]

    # promo_render는 자막 스타일을 쓰지 않아 바꿀 수 없다
    res = client.post(f"{PROJECTS}/{pid}/shorts/promo-1/style", json={"style": "full_subtitle"})
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"

    res = client.post(f"{PROJECTS}/{pid}/shorts/promo-1/hook-title", json={"hook_title": "새 제목"})
    assert res.status_code == 200 and res.json()["status"] == "rendering"
    job = claim(client)
    assert job["kind"] == "promo_render" and job["payload"]["storyboard"]["hook_title"] == "새 제목"


def test_잘못된_사진_요청은_422(client):
    heic = [{"filename": "a.heic", "content_type": "image/heic", "size_bytes": 10}]
    assert client.post(f"{PROJECTS}/photo", json={"prompt": "홍보", "photos": heic}).status_code == 422
    assert client.post(f"{PROJECTS}/photo", json={"prompt": "홍보", "photos": []}).status_code == 422
    assert client.post(f"{PROJECTS}/photo", json={"prompt": "", "photos": PHOTOS}).status_code == 422


def test_사진_프로젝트는_업로드_URL_재발급이_409(client):
    pid = client.post(f"{PROJECTS}/photo", json={"prompt": "홍보", "photos": PHOTOS}).json()["project"]["id"]
    assert client.post(f"{PROJECTS}/{pid}/upload-url").status_code == 409


def test_영상_프로젝트는_kind가_video다(client):
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    pid = res.json()["project"]["id"]
    project = client.get(f"{PROJECTS}/{pid}").json()
    assert project["kind"] == "video" and project["prompt"] is None
