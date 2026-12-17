"""나눠 올리기(멀티파트 업로드) API 테스트. 저장소는 대역이다."""

from uuid import uuid4

from tests.integration.editing.conftest import AUTH, JOBS, PROJECTS, claim


def _create(client, size: int = 1000) -> str:
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": size})
    assert res.status_code == 201, res.text
    return res.json()["project"]["id"]


def _parts(n: int) -> list[dict]:
    return [{"part_number": i, "etag": f'"e{i}"'} for i in range(1, n + 1)]


def test_multipart_upload_flow_starts_preprocessing(client, storage):
    project_id = _create(client)
    res = client.post(f"{PROJECTS}/{project_id}/multipart-upload")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["part_size"] == 300
    assert [(p["part_number"], p["size"]) for p in body["parts"]] == [(1, 300), (2, 300), (3, 300), (4, 100)]
    assert body["parts"][0]["upload_url"].startswith(f"https://fake/part/projects/{project_id}/source?")

    res = client.post(f"{PROJECTS}/{project_id}/multipart-upload/parts",
                      json={"upload_id": body["upload_id"], "part_numbers": [2]})
    assert res.status_code == 200 and [p["part_number"] for p in res.json()["parts"]] == [2]

    res = client.post(f"{PROJECTS}/{project_id}/multipart-upload/complete",
                      json={"upload_id": body["upload_id"], "parts": _parts(4)})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "preprocessing"
    assert claim(client)["kind"] == "preprocess"
    # 다시 보내도 현재 상태를 돌려주고 작업을 더 만들지 않는다
    again = client.post(f"{PROJECTS}/{project_id}/multipart-upload/complete",
                        json={"upload_id": body["upload_id"], "parts": _parts(4)})
    assert again.status_code == 200 and again.json()["status"] == "preprocessing"
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w2"}, headers=AUTH).status_code == 204
    # 업로드 대기가 지나면 새로 시작할 수 없다
    assert client.post(f"{PROJECTS}/{project_id}/multipart-upload").status_code == 409


def test_multipart_complete_with_wrong_parts_is_422(client, storage):
    project_id = _create(client)
    upload_id = client.post(f"{PROJECTS}/{project_id}/multipart-upload").json()["upload_id"]
    res = client.post(f"{PROJECTS}/{project_id}/multipart-upload/complete",
                      json={"upload_id": upload_id, "parts": _parts(3)})
    assert res.status_code == 422 and res.json()["error"] == "InvalidUpload"
    res = client.post(f"{PROJECTS}/{project_id}/multipart-upload/parts",
                      json={"upload_id": upload_id, "part_numbers": [9]})
    assert res.status_code == 422 and res.json()["error"] == "InvalidUpload"


def test_multipart_abort_is_204(client, storage):
    project_id = _create(client)
    upload_id = client.post(f"{PROJECTS}/{project_id}/multipart-upload").json()["upload_id"]
    res = client.post(f"{PROJECTS}/{project_id}/multipart-upload/abort", json={"upload_id": upload_id})
    assert res.status_code == 204
    assert storage.aborted == [(f"projects/{project_id}/source", upload_id)]


def test_multipart_requests_are_validated(client, storage):
    project_id = _create(client)
    base = f"{PROJECTS}/{project_id}/multipart-upload"
    assert client.post(f"{base}/abort", json={"upload_id": ""}).status_code == 422
    assert client.post(f"{base}/abort", json={"upload_id": "u\x00"}).status_code == 422
    assert client.post(f"{base}/abort", json={"upload_id": "u", "extra": 1}).status_code == 422
    assert client.post(f"{base}/parts", json={"upload_id": "u", "part_numbers": []}).status_code == 422
    assert client.post(f"{base}/complete", json={"upload_id": "u", "parts": []}).status_code == 422
    assert client.post(f"{base}/complete",
                       json={"upload_id": "u", "parts": [{"part_number": 0, "etag": "x"}]}).status_code == 422


def test_multipart_on_other_users_or_missing_project_is_404(client, storage):
    assert client.post(f"{PROJECTS}/{uuid4()}/multipart-upload").status_code == 404
    res = client.post(f"{PROJECTS}/{uuid4()}/multipart-upload/abort", json={"upload_id": "u"})
    assert res.status_code == 404


def test_multipart_requires_login(anonymous):
    assert anonymous.post(f"{PROJECTS}/{uuid4()}/multipart-upload").status_code == 401
