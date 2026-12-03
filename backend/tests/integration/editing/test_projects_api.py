"""프로젝트 API 흐름 테스트."""

from uuid import uuid4

from tests.integration.editing.conftest import PROJECTS, claim, complete, create_uploaded_project


def test_speech_flow_reaches_done_with_download_urls(client, storage):
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    assert res.status_code == 201
    body = res.json()
    project_id = body["project"]["id"]
    assert body["project"]["status"] == "awaiting_upload"
    assert body["upload_url"] == f"https://fake/put/projects/{project_id}/source"
    assert body["upload_headers"] == {"Content-Type": "video/mp4"}

    storage.sizes[f"projects/{project_id}/source"] = 100
    res = client.post(f"{PROJECTS}/{project_id}/upload-complete")
    assert res.status_code == 200
    assert res.json()["status"] == "preprocessing"

    job = claim(client)
    assert job["kind"] == "preprocess" and job["project_id"] == project_id and job["attempt"] == 1
    assert job["source_url"] == f"https://fake/get/projects/{project_id}/source"
    complete(client, job["job_id"], {
        "media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "thumbs/p1.jpg"}],
    })
    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "awaiting_protagonist"
    assert project["persons"] == [{
        "person_id": "p1", "thumbnail_url": f"https://fake/get/projects/{project_id}/artifacts/thumbs/p1.jpg",
    }]

    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": "p1"})
    assert res.status_code == 200
    assert res.json()["status"] == "analyzing" and res.json()["blur_enabled"] is True

    job = claim(client)
    assert job["kind"] == "analyze" and job["payload"]["protagonist_person_id"] == "p1"
    complete(client, job["job_id"], {"transcript": [
        {"segment_id": "s1", "start": 0, "end": 1.5, "text": "안녕"},
        {"segment_id": "s2", "start": 1.5, "end": 3, "text": "하세요"},
    ]})
    res = client.get(f"{PROJECTS}/{project_id}/transcript")
    assert res.status_code == 200
    assert [s["text"] for s in res.json()["segments"]] == ["안녕", "하세요"]

    res = client.post(f"{PROJECTS}/{project_id}/transcript/confirm",
                      json={"edits": [{"segment_id": "s1", "text": "반가워"}]})
    assert res.status_code == 200 and res.json()["status"] == "planning"

    job = claim(client)
    assert job["kind"] == "plan"
    assert [s["text"] for s in job["payload"]["transcript"]] == ["반가워", "하세요"]
    complete(client, job["job_id"], {"shorts": [
        {"short_id": "sh1", "title": "첫 숏폼", "style": "highlight", "start": 0, "end": 3, "edl": {"cuts": []}},
    ]})

    job = claim(client)
    assert job["kind"] == "render" and job["payload"]["shorts"][0]["short_id"] == "sh1"
    complete(client, job["job_id"], {"outputs": [{"short_id": "sh1", "output_name": "shorts/sh1.mp4"}]})

    res = client.get(f"{PROJECTS}/{project_id}/shorts")
    assert res.status_code == 200
    [short] = res.json()["shorts"]
    assert short["short_id"] == "sh1" and short["index"] == 0 and short["style"] == "highlight"
    assert short["download_url"] == f"https://fake/get/projects/{project_id}/artifacts/shorts/sh1.mp4"
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"


def test_silent_flow_skips_transcript_review(client, storage):
    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    complete(client, job["job_id"], {"media_kind": "silent", "persons": []})

    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": None, "blur_enabled": False})
    assert res.status_code == 200 and res.json()["blur_enabled"] is False

    job = claim(client)
    assert job["kind"] == "analyze"
    complete(client, job["job_id"], {"transcript": []})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "planning"

    job = claim(client)
    assert job["kind"] == "plan" and job["payload"]["media_kind"] == "silent"
    complete(client, job["job_id"], {"shorts": [
        {"short_id": "sh1", "title": "t", "style": "full_subtitle", "start": 0, "end": 2, "edl": {}},
    ]})
    job = claim(client)
    complete(client, job["job_id"], {"outputs": [{"short_id": "sh1", "output_name": "sh1.mp4"}]})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"


def test_unknown_project_is_404(client):
    res = client.get(f"{PROJECTS}/{uuid4()}")
    assert res.status_code == 404
    assert res.json()["error"] == "ProjectNotFound"


def test_invalid_uuid_path_is_422(client):
    assert client.get(f"{PROJECTS}/not-a-uuid").status_code == 422


def test_invalid_create_requests_are_422(client):
    bad_bodies = [
        {"filename": "", "content_type": "video/mp4", "size_bytes": 1},
        {"filename": "a" * 256, "content_type": "video/mp4", "size_bytes": 1},
        {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 0},
    ]
    for body in bad_bodies:
        assert client.post(PROJECTS, json=body).status_code == 422

    res = client.post(PROJECTS, json={"filename": "a.txt", "content_type": "text/plain", "size_bytes": 1})
    assert res.status_code == 422 and res.json()["error"] == "InvalidUpload"
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/x\r\nX-Evil: 1", "size_bytes": 1})
    assert res.status_code == 422 and res.json()["error"] == "InvalidUpload"


def test_nul_in_public_strings_is_422(client, storage):
    res = client.post(PROJECTS, json={"filename": "a\x00.mp4", "content_type": "video/mp4", "size_bytes": 1})
    assert res.status_code == 422

    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    complete(client, job["job_id"], {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg"}]})
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": "p" * 101})
    assert res.status_code == 422
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": "p1\x00"})
    assert res.status_code == 422
    assert client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": "p1"}).status_code == 200
    job = claim(client)
    complete(client, job["job_id"], {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x"}]})
    res = client.post(f"{PROJECTS}/{project_id}/transcript/confirm",
                      json={"edits": [{"segment_id": "s1", "text": "a\x00b"}]})
    assert res.status_code == 422
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "awaiting_transcript_review"


def test_upload_complete_without_object_is_409(client):
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    res = client.post(f"{PROJECTS}/{res.json()['project']['id']}/upload-complete")
    assert res.status_code == 409 and res.json()["error"] == "UploadIncomplete"


def test_wrong_state_and_unknown_person(client, storage):
    project_id = create_uploaded_project(client, storage)
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": "p1"})
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"
    res = client.post(f"{PROJECTS}/{project_id}/transcript/confirm", json={"edits": []})
    assert res.status_code == 409

    job = claim(client)
    complete(client, job["job_id"], {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg"}]})
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_id": "nobody"})
    assert res.status_code == 422 and res.json()["error"] == "UnknownPerson"
