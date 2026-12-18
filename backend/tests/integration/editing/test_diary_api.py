"""영상 여행일지·브이로그 API 테스트: 만들기, 입력 URL 다시 받기, diary_compose → diary_render, 좌표 없음."""

from uuid import uuid4

from tests.integration.editing.conftest import AUTH, JOBS, PROJECTS, claim, complete, login

ITEMS = [
    {"filename": "c1.mp4", "content_type": "video/mp4", "size_bytes": 100},
    {"filename": "p2.jpg", "content_type": "image/jpeg", "size_bytes": 12},
    {"filename": "c3.mov", "content_type": "video/quicktime", "size_bytes": 300},
]
NAMES = ["inputs/1.mp4", "inputs/2.jpg", "inputs/3.mov"]
SCENE = {"start": 0.0, "end": 5.0, "caption": "바다 앞에서", "caption_at": "bottom", "sound": "original", "motion": None}
STORYBOARD = {
    "hook_title": "부산, 사흘의 기록",
    "scenes": [{"item": n, **SCENE} for n in (1, 2, 3)],
    "end_card": {"title": "부산 여행", "cta": ""},
    "music": "calm",
}


def create(client, **body):
    return client.post(f"{PROJECTS}/diary", json={"style": "travel", "prompt": "부산 여행", "items": ITEMS, **body})


def uploaded(client, storage, **body) -> str:
    res = create(client, **body)
    assert res.status_code == 201, res.text
    pid = res.json()["project"]["id"]
    for item, name in zip(ITEMS, NAMES):
        storage.sizes[f"projects/{pid}/artifacts/{name}"] = item["size_bytes"]
    assert client.post(f"{PROJECTS}/{pid}/upload-complete").json()["status"] == "planning"
    return pid


def test_여행일지_영상을_만들고_장면_영상으로_완료까지_간다(client, storage):
    res = create(client)
    assert res.status_code == 201, res.text
    body = res.json()
    pid = body["project"]["id"]
    assert body["project"]["kind"] == "travel_video" and body["project"]["show_place"] is True
    assert body["project"]["blur_enabled"] is True
    assert [u["name"] for u in body["uploads"]] == NAMES
    assert body["uploads"][2]["upload_headers"] == {"Content-Type": "video/quicktime"}
    for item, name in zip(ITEMS, NAMES):
        storage.sizes[f"projects/{pid}/artifacts/{name}"] = item["size_bytes"]
    assert client.post(f"{PROJECTS}/{pid}/upload-complete").json()["status"] == "planning"

    job = claim(client)
    assert job["kind"] == "diary_compose"
    assert job["payload"] == {"style": "travel", "prompt": "부산 여행", "show_place": True, "blur": True,
                              "items": [{"name": "inputs/1.mp4", "kind": "clip"},
                                        {"name": "inputs/2.jpg", "kind": "photo"},
                                        {"name": "inputs/3.mov", "kind": "clip"}]}
    # 장면 영상·메타 요약 없이 끝내면 422
    res = client.post(f"{JOBS}/{job['job_id']}/complete",
                      json={"worker_id": "w1", "result": {"storyboard": STORYBOARD}}, headers=AUTH)
    assert res.status_code == 422, res.text
    for name in ("diary/meta.json", "clean/scenes/1.mp4", "clean/scenes/2.mp4"):
        storage.sizes[f"projects/{pid}/artifacts/{name}"] = 1
    res = client.post(f"{JOBS}/{job['job_id']}/complete",
                      json={"worker_id": "w1", "result": {"storyboard": STORYBOARD}}, headers=AUTH)
    assert res.status_code == 422 and "clean/scenes/3.mp4" in res.text
    storage.sizes[f"projects/{pid}/artifacts/clean/scenes/3.mp4"] = 1
    complete(client, storage, job, {"storyboard": STORYBOARD})  # 15 + 2.5 = 17.5초

    job = claim(client)
    assert job["kind"] == "diary_render"
    assert job["payload"]["scenes"] == ["clean/scenes/1.mp4", "clean/scenes/2.mp4", "clean/scenes/3.mp4"]
    assert job["payload"]["storyboard"]["hook_title"] == "부산, 사흘의 기록"
    complete(client, storage, job, {"outputs": [
        {"short_id": "diary-1", "output_name": "shorts/diary-1.mp4", "duration": 17.5}]})
    project = client.get(f"{PROJECTS}/{pid}").json()
    assert project["kind"] == "travel_video" and project["status"] == "done"
    [short] = client.get(f"{PROJECTS}/{pid}/shorts").json()["shorts"]
    assert short["short_id"] == "diary-1" and short["download_url"]

    res = client.post(f"{PROJECTS}/{pid}/shorts/diary-1/hook-title", json={"hook_title": "새 제목"})
    assert res.status_code == 200
    job = claim(client)
    assert job["kind"] == "diary_render" and job["payload"]["storyboard"]["hook_title"] == "새 제목"
    assert job["payload"]["scenes"] == ["clean/scenes/1.mp4", "clean/scenes/2.mp4", "clean/scenes/3.mp4"]
    complete(client, storage, job, {"outputs": [{"short_id": "diary-1", "output_name": "shorts/diary-1.mp4"}]})

    res = client.post(f"{PROJECTS}/{pid}/shorts/diary-1/style", json={"style": "full_subtitle"})
    assert res.status_code == 409, res.text


def test_diary_storyboard_rules_are_422(client, storage):
    uploaded(client, storage)
    job = claim(client)
    pid = job["project_id"]
    for name in ("diary/meta.json", *(f"clean/scenes/{k}.mp4" for k in range(1, 4))):
        storage.sizes[f"projects/{pid}/artifacts/{name}"] = 1
    backwards = {**STORYBOARD, "scenes": [{"item": n, **SCENE} for n in (2, 1, 3)]}
    too_long = {**STORYBOARD, "scenes": [{"item": n, **SCENE, "end": 8.5} for n in (1, 2, 3)]}
    too_short = {**STORYBOARD, "scenes": [{"item": n, **SCENE, "end": 4.0} for n in (1, 2, 3)]}
    for bad in (backwards, too_long, too_short):
        res = client.post(f"{JOBS}/{job['job_id']}/complete",
                          json={"worker_id": "w1", "result": {"storyboard": bad}}, headers=AUTH)
        assert res.status_code == 422, res.text
    assert client.get(f"{PROJECTS}/{pid}").json()["status"] == "planning"


def test_create_diary_validation(client):
    vlog = create(client, style="vlog", prompt="").json()["project"]
    assert vlog["kind"] == "vlog" and vlog["prompt"] == "" and vlog["show_place"] is False
    assert create(client, style="vlog", show_place=True).json()["project"]["show_place"] is True
    photo = {"filename": "p.jpg", "content_type": "image/jpeg", "size_bytes": 10}
    for bad in (
        dict(items=ITEMS[:2]),
        dict(items=ITEMS * 7),  # 21개
        dict(items=[photo] * 3),  # 클립 없음
        dict(items=[*ITEMS[:2], {**photo, "content_type": "image/heic"}]),
        dict(items=[*ITEMS[:2], {**photo, "size_bytes": 15 * 1024 * 1024 + 1}]),
        dict(items=[{**ITEMS[0], "size_bytes": 2 * 1024 ** 3 + 1}, *ITEMS[1:]]),
        dict(items=[{**ITEMS[0], "size_bytes": 2 * 1024 ** 3}, {**ITEMS[0], "size_bytes": 2 * 1024 ** 3}, photo]),
        dict(prompt=""),  # 여행일지 메모는 필수
        dict(prompt="가" * 501),
        dict(style="cooking"),
        dict(lat=37.5),  # 모르는 키
        dict(items=[{**ITEMS[0], "gps": "x"}, *ITEMS[1:]]),
    ):
        assert create(client, **bad).status_code == 422, bad


def test_input_upload_urls(client, storage, db_session):
    pid = create(client).json()["project"]["id"]
    url = f"{PROJECTS}/{pid}/input-upload-urls"
    res = client.post(url, json={"names": ["inputs/3.mov"]})
    assert res.status_code == 200, res.text
    [upload] = res.json()["uploads"]
    assert upload["name"] == "inputs/3.mov" and upload["upload_headers"] == {"Content-Type": "video/quicktime"}
    assert upload["upload_url"].endswith(f"projects/{pid}/artifacts/inputs/3.mov")
    assert client.post(url, json={"names": []}).status_code == 422
    assert client.post(url, json={"names": ["inputs/9.mp4"]}).status_code == 422
    assert client.post(url, json={"names": ["inputs/1.mp4"], "extra": 1}).status_code == 422
    # 영상 프로젝트는 409
    video = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 10})
    assert client.post(f"{PROJECTS}/{video.json()['project']['id']}/input-upload-urls",
                       json={"names": ["inputs/1.mp4"]}).status_code == 409
    # 남의 프로젝트는 404
    login(client, db_session, uuid4())
    res = client.post(url, json={"names": ["inputs/1.mp4"]})
    assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def test_input_upload_urls_after_upload_is_409(client, storage):
    pid = uploaded(client, storage)
    assert client.post(f"{PROJECTS}/{pid}/input-upload-urls", json={"names": ["inputs/1.mp4"]}).status_code == 409


def test_clips_too_long_is_final(client, storage):
    pid = uploaded(client, storage, style="vlog")
    job = claim(client, kinds=["diary_compose"])
    res = client.post(f"{JOBS}/{job['job_id']}/fail", headers=AUTH,
                      json={"worker_id": "w1", "error": "clip 181s", "retryable": True, "reason": "clips_too_long"})
    assert res.status_code == 204, res.text
    project = client.get(f"{PROJECTS}/{pid}").json()
    assert project["status"] == "failed" and project["failure_code"] == "clips_too_long"
    assert project["failed_stage"] == "diary_compose" and project["retries_left"] == 0
    assert project["failure_reason"] == "영상이 너무 길어요. 클립은 3분, 합계 10분 이하로 올려 주세요"
    assert client.post(f"{PROJECTS}/{pid}/retry").status_code == 409


def test_old_worker_does_not_claim_diary_jobs(client, storage):
    uploaded(client, storage)
    res = client.post(f"{JOBS}/claim", headers=AUTH,
                      json={"worker_id": "old", "kinds": ["preprocess", "analyze", "plan", "render", "compose",
                                                          "promo_render"]})
    assert res.status_code == 204, res.text
