"""프로젝트 API 흐름 테스트."""

from uuid import uuid4

from apps.editing.dependencies.editing_dependencies import get_editing_settings
from apps.editing.domain.errors import StorageUnavailable
from tests.pure.editing.fakes import SETTINGS

from tests.integration.editing.conftest import (
    AUTH,
    JOBS,
    OWNER,
    PROJECTS,
    claim,
    complete,
    create_uploaded_project,
    tracked_persons_result,
)


def test_speech_flow_reaches_done_with_download_urls(client, storage):
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    assert res.status_code == 201
    body = res.json()
    project_id = body["project"]["id"]
    assert body["project"]["status"] == "awaiting_upload"
    assert body["project"]["source_url"] is None  # 업로드 전에는 원본이 없다
    assert body["upload_url"] == f"https://fake/put/projects/{project_id}/source"
    assert body["upload_headers"] == {"Content-Type": "video/mp4"}

    storage.sizes[f"projects/{project_id}/source"] = 100
    res = client.post(f"{PROJECTS}/{project_id}/upload-complete")
    assert res.status_code == 200
    assert res.json()["status"] == "preprocessing"
    assert res.json()["source_url"] == f"https://fake/get/projects/{project_id}/source"  # 자막 검토 플레이어용

    job = claim(client)
    assert job["kind"] == "preprocess" and job["project_id"] == project_id and job["attempt"] == 1
    assert job["source_url"] == f"https://fake/get/projects/{project_id}/source"
    complete(client, storage, job, {
        "media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "thumbs/p1.jpg"}],
    })
    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "awaiting_protagonist"
    thumb = f"https://fake/get/projects/{project_id}/artifacts/thumbs/p1.jpg"
    assert project["persons"] == [{  # 합치지 않은 인물의 members는 자기 자신만. 트랙 목록이 없는 예전 결과는 tracks가 빈 목록
        "person_id": "p1", "thumbnail_url": thumb,
        "members": [{"person_id": "p1", "thumbnail_url": thumb, "tracks": [], "split_from": None}],
    }]

    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    assert res.status_code == 200
    assert res.json()["status"] == "analyzing" and res.json()["blur_enabled"] is True
    assert res.json()["reframe_enabled"] is True  # 기본 켬
    assert res.json()["protagonist_person_ids"] == ["p1"] and res.json()["failure_code"] is None

    job = claim(client)
    assert job["kind"] == "analyze" and job["payload"]["protagonist_person_ids"] == ["p1"]
    assert job["payload"]["protagonist_track_ids"] == []
    complete(client, storage, job, {"transcript": [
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
    complete(client, storage, job, {"shorts": [
        {"short_id": "sh1", "title": "첫 숏폼", "style": "highlight", "start": 0, "end": 3,
         "edl": {"version": 1, "cuts": [{"start": 0, "end": 1}, {"start": 2, "end": 3}]}},
    ]})

    job = claim(client)
    assert job["kind"] == "render" and job["payload"]["shorts"][0]["short_id"] == "sh1"
    complete(client, storage, job, {"outputs": [{"short_id": "sh1", "output_name": "shorts/sh1.mp4"}]})

    res = client.get(f"{PROJECTS}/{project_id}/shorts")
    assert res.status_code == 200
    [short] = res.json()["shorts"]
    assert short["short_id"] == "sh1" and short["index"] == 0 and short["style"] == "highlight"
    assert short["download_url"] == f"https://fake/get/projects/{project_id}/artifacts/shorts/sh1.mp4"
    assert short["cuts"] == [{"start": 0, "end": 1}, {"start": 2, "end": 3}]
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"


def test_silent_flow_skips_transcript_review(client, storage):
    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    complete(client, storage, job, {"media_kind": "silent", "persons": []})

    res = client.post(f"{PROJECTS}/{project_id}/protagonist",
                      json={"person_ids": [], "blur_enabled": False, "reframe_enabled": False})
    assert res.status_code == 200 and res.json()["blur_enabled"] is False and res.json()["reframe_enabled"] is False

    job = claim(client)
    assert job["kind"] == "analyze"
    complete(client, storage, job, {"transcript": []})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "planning"

    job = claim(client)
    assert job["kind"] == "plan" and job["payload"]["media_kind"] == "silent"
    assert job["payload"]["protagonist_person_ids"] == [] and job["payload"]["reframe_enabled"] is False
    complete(client, storage, job, {"shorts": [
        {"short_id": "sh1", "title": "t", "style": "full_subtitle", "start": 0, "end": 2,
         "edl": {"version": 1, "cuts": [{"start": 0, "end": 2}]}},
    ]})
    job = claim(client)
    complete(client, storage, job, {"outputs": [{"short_id": "sh1", "output_name": "sh1.mp4"}]})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"


def test_project_limits_are_429_with_error_name(client, overrides, storage):
    overrides[get_editing_settings] = lambda: SETTINGS.model_copy(
        update={"max_active_projects_per_user": 1, "max_daily_projects_per_user": 3})
    body = {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 1}
    assert client.post(PROJECTS, json=body).status_code == 201  # 업로드 대기는 진행 중으로 세지 않는다
    create_uploaded_project(client, storage)  # preprocessing: 진행 중 1개
    res = client.post(PROJECTS, json=body)
    assert res.status_code == 429 and res.json()["error"] == "TooManyActiveProjects"
    photo = {"prompt": "말차 라떼", "photos": [{"filename": "a.jpg", "content_type": "image/jpeg", "size_bytes": 1}]}
    assert client.post(f"{PROJECTS}/photo", json=photo).json()["error"] == "TooManyActiveProjects"
    overrides[get_editing_settings] = lambda: SETTINGS.model_copy(
        update={"max_active_projects_per_user": 5, "max_daily_projects_per_user": 2})
    res = client.post(PROJECTS, json=body)
    assert res.status_code == 429 and res.json()["error"] == "DailyProjectLimitReached"


def test_upload_complete_and_service_limits_are_429(client, overrides, storage):
    overrides[get_editing_settings] = lambda: SETTINGS.model_copy(update={"max_active_projects_per_user": 1})
    body = {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 1}
    waiting = client.post(PROJECTS, json=body).json()["project"]["id"]
    storage.sizes[f"projects/{waiting}/source"] = 1
    create_uploaded_project(client, storage)  # 진행 중 1개
    res = client.post(f"{PROJECTS}/{waiting}/upload-complete")
    assert res.status_code == 429 and res.json()["error"] == "TooManyActiveProjects"
    assert client.get(f"{PROJECTS}/{waiting}").json()["status"] == "awaiting_upload"

    overrides[get_editing_settings] = lambda: SETTINGS.model_copy(update={"max_active_projects_total": 1})
    res = client.post(PROJECTS, json=body)
    assert res.status_code == 429
    assert res.json() == {"error": "ServiceBusy", "detail": "지금 이용자가 많아요. 잠시 뒤 다시 시도해 주세요"}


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
    complete(client, storage, job, {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg"}]})
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p" * 101]})
    assert res.status_code == 422
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1\x00"]})
    assert res.status_code == 422
    assert client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]}).status_code == 200
    job = claim(client)
    complete(client, storage, job, {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x"}]})
    res = client.post(f"{PROJECTS}/{project_id}/transcript/confirm",
                      json={"edits": [{"segment_id": "s1", "text": "a\x00b"}]})
    assert res.status_code == 422
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "awaiting_transcript_review"


VIDEO = {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100}


def test_create_project_with_prompt_returns_it(client, storage):
    res = client.post(PROJECTS, json={**VIDEO, "prompt": "  웃긴 장면만 30초로 "})
    assert res.status_code == 201
    project = res.json()["project"]
    assert project["prompt"] == "웃긴 장면만 30초로" and project["prompt_note"] is None
    assert client.get(f"{PROJECTS}/{project['id']}").json()["prompt"] == "웃긴 장면만 30초로"
    assert client.post(PROJECTS, json={**VIDEO, "prompt": "가" * 500}).status_code == 201
    assert client.post(PROJECTS, json={**VIDEO, "prompt": "   "}).json()["project"]["prompt"] is None


def test_create_project_without_prompt_key(client):
    res = client.post(PROJECTS, json=VIDEO)
    assert res.status_code == 201
    assert res.json()["project"]["prompt"] is None and res.json()["project"]["prompt_note"] is None
    assert client.post(PROJECTS, json={**VIDEO, "prompt": None}).json()["project"]["prompt"] is None


def test_create_project_prompt_over_500_422(client):
    assert client.post(PROJECTS, json={**VIDEO, "prompt": "가" * 501}).status_code == 422
    assert client.post(PROJECTS, json={**VIDEO, "prompt": 3}).status_code == 422


def test_create_project_prompt_nul_422(client):
    assert client.post(PROJECTS, json={**VIDEO, "prompt": "웃긴\x00장면"}).status_code == 422


def test_prompt_reaches_plan_and_prompt_note_is_in_response(client, storage):
    res = client.post(PROJECTS, json={**VIDEO, "prompt": "사람 나오는 장면 위주로"})
    project_id = res.json()["project"]["id"]
    storage.sizes[f"projects/{project_id}/source"] = 100
    client.post(f"{PROJECTS}/{project_id}/upload-complete")
    complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": [], "blur_enabled": False})
    complete(client, storage, claim(client), {"transcript": []})
    job = claim(client)
    assert job["kind"] == "plan" and job["payload"]["prompt"] == "사람 나오는 장면 위주로"
    complete(client, storage, job, {
        "shorts": [{"short_id": "sh1", "title": "t", "style": "full_subtitle", "start": 0, "end": 2,
                    "edl": {"version": 1, "cuts": [{"start": 0, "end": 2}]}}],
        "prompt_note": {"status": "partial", "note": "사람이 나온 장면이 적어 일부만 골랐어요"},
    })
    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["prompt_note"] == {"status": "partial", "note": "사람이 나온 장면이 적어 일부만 골랐어요"}


def test_upload_complete_without_object_is_409(client):
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    res = client.post(f"{PROJECTS}/{res.json()['project']['id']}/upload-complete")
    assert res.status_code == 409 and res.json()["error"] == "UploadIncomplete"


def test_wrong_state_and_unknown_person(client, storage):
    project_id = create_uploaded_project(client, storage)
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"
    res = client.post(f"{PROJECTS}/{project_id}/transcript/confirm", json={"edits": []})
    assert res.status_code == 409

    job = claim(client)
    complete(client, storage, job, {"media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "p1.jpg"}]})
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["nobody"]})
    assert res.status_code == 422 and res.json()["error"] == "UnknownPerson"


def to_awaiting_protagonist(client, storage, persons=("p1", "p2")) -> str:
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "speech", "persons": [
        {"person_id": p, "thumbnail_name": f"persons/{p}.jpg"} for p in persons]})
    return project_id


def test_upload_complete_twice_returns_current_project(client, storage):
    project_id = create_uploaded_project(client, storage)
    res = client.post(f"{PROJECTS}/{project_id}/upload-complete")
    assert res.status_code == 200 and res.json()["status"] == "preprocessing"
    claim(client)
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w2"}, headers=AUTH).status_code == 204  # 작업은 하나


def test_select_several_person_ids_and_repeat(client, storage):
    project_id = to_awaiting_protagonist(client, storage)
    body = {"person_ids": ["p2", "p1"], "blur_enabled": True}
    first = client.post(f"{PROJECTS}/{project_id}/protagonist", json=body)
    assert first.status_code == 200 and first.json()["protagonist_person_ids"] == ["p2", "p1"]
    again = client.post(f"{PROJECTS}/{project_id}/protagonist", json=body)
    assert again.status_code == 200 and again.json() == first.json()
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"
    job = claim(client)
    assert job["payload"]["protagonist_person_ids"] == ["p2", "p1"]
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w2"}, headers=AUTH).status_code == 204


def test_select_protagonist_rejects_bad_id_lists(client, storage):
    project_id = to_awaiting_protagonist(client, storage)
    url = f"{PROJECTS}/{project_id}/protagonist"
    assert client.post(url, json={"person_ids": ["p1"] * 21}).status_code == 422
    assert client.post(url, json={"person_ids": [""]}).status_code == 422
    assert client.post(url, json={}).status_code == 422
    res = client.post(url, json={"person_ids": ["p1", "p1"]})
    assert res.status_code == 422 and res.json()["error"] == "InvalidValue"


# 인물 합치기·되돌리기


def _ids(res) -> list[str]:
    return [p["person_id"] for p in res.json()["persons"]]


def test_merge_persons_then_select_covers_every_member(client, storage):
    project_id = to_awaiting_protagonist(client, storage, persons=("p1", "p2", "p3"))
    res = client.post(f"{PROJECTS}/{project_id}/persons/merge", json={"person_ids": ["p3", "p1"]})
    assert res.status_code == 200 and res.json()["status"] == "awaiting_protagonist" and _ids(res) == ["p1", "p2"]
    assert [m["person_id"] for m in res.json()["persons"][0]["members"]] == ["p1", "p3"]
    assert res.json()["persons"][0]["members"][1]["thumbnail_url"].endswith("/persons/p3.jpg")
    assert [m["person_id"] for m in res.json()["persons"][1]["members"]] == ["p2"]
    assert _ids(client.get(f"{PROJECTS}/{project_id}")) == ["p1", "p2"]  # 저장된다
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers=AUTH).status_code == 204  # 작업 없음

    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    assert res.status_code == 200 and res.json()["protagonist_person_ids"] == ["p1", "p3"]
    assert claim(client)["payload"]["protagonist_person_ids"] == ["p1", "p3"]  # p2는 블러 대상으로 남는다
    res = client.post(f"{PROJECTS}/{project_id}/persons/reset")
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"


def test_reset_persons_restores_groups(client, storage):
    project_id = to_awaiting_protagonist(client, storage, persons=("p1", "p2", "p3"))
    client.post(f"{PROJECTS}/{project_id}/persons/merge", json={"person_ids": ["p1", "p2"]})
    res = client.post(f"{PROJECTS}/{project_id}/persons/reset")
    assert res.status_code == 200 and _ids(res) == ["p1", "p2", "p3"]
    assert _ids(client.get(f"{PROJECTS}/{project_id}")) == ["p1", "p2", "p3"]


def test_merge_over_protagonist_limit_is_422_with_reason(client, storage):
    project_id = to_awaiting_protagonist(client, storage, persons=[f"p{i}" for i in range(1, 22)])
    url = f"{PROJECTS}/{project_id}/persons/merge"
    assert client.post(url, json={"person_ids": [f"p{i}" for i in range(1, 21)]}).status_code == 200
    res = client.post(url, json={"person_ids": ["p1", "p21"]})
    assert res.status_code == 422 and res.json()["error"] == "TooManyMergedPersons"
    assert "20" in res.json()["detail"]


def test_merge_persons_validation_and_state(client, storage, db_session):
    from tests.integration.editing.conftest import login

    project_id = create_uploaded_project(client, storage)
    url = f"{PROJECTS}/{project_id}/persons/merge"
    res = client.post(url, json={"person_ids": ["p1", "p2"]})
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"
    complete(client, storage, claim(client), {"media_kind": "speech", "persons": [
        {"person_id": p, "thumbnail_name": f"persons/{p}.jpg"} for p in ("p1", "p2")]})
    res = client.post(url, json={"person_ids": ["p1", "nobody"]})
    assert res.status_code == 422 and res.json()["error"] == "UnknownPerson"
    res = client.post(url, json={"person_ids": ["p1", "p1"]})
    assert res.status_code == 422 and res.json()["error"] == "InvalidValue"
    for body in ({"person_ids": ["p1"]}, {"person_ids": ["p1"] * 21}, {}, {"person_ids": ["p1", ""]},
                 {"person_ids": ["p1", "p2"], "extra": 1}):
        assert client.post(url, json=body).status_code == 422
    login(client, db_session, uuid4())  # 다른 사용자
    for res in (client.post(url, json={"person_ids": ["p1", "p2"]}),
                client.post(f"{PROJECTS}/{project_id}/persons/reset")):
        assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


# 인물 나누기


def to_tracked_protagonist(client, storage) -> str:
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), tracked_persons_result())
    return project_id


def test_split_person_then_select_sends_track_ids(client, storage):
    project_id = to_tracked_protagonist(client, storage)
    url = f"https://fake/get/projects/{project_id}/artifacts"
    res = client.post(f"{PROJECTS}/{project_id}/persons/split", json={"track_ids": ["t2"]})
    assert res.status_code == 200 and res.json()["status"] == "awaiting_protagonist"
    assert _ids(res) == ["p1", "s1", "p2"]
    p1, s1, _ = res.json()["persons"]
    assert p1["thumbnail_url"] == f"{url}/tracks/t1.jpg"
    assert p1["members"] == [{"person_id": "p1", "thumbnail_url": f"{url}/tracks/t1.jpg", "split_from": None, "tracks": [
        {"track_id": "t1", "thumbnail_url": f"{url}/tracks/t1.jpg"}, {"track_id": "t3", "thumbnail_url": None}]}]
    assert s1["members"] == [{"person_id": "s1", "thumbnail_url": f"{url}/tracks/t2.jpg", "split_from": "p1",
                              "tracks": [{"track_id": "t2", "thumbnail_url": f"{url}/tracks/t2.jpg"}]}]
    assert _ids(client.get(f"{PROJECTS}/{project_id}")) == ["p1", "s1", "p2"]  # 저장된다
    assert client.post(f"{PROJECTS}/{project_id}/persons/split", json={"track_ids": ["t2"]}).status_code == 200  # 재전송
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers=AUTH).status_code == 204  # 작업 없음

    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    assert res.status_code == 200 and res.json()["protagonist_person_ids"] == ["p1"]
    payload = claim(client)["payload"]  # 떼어 낸 t2는 주인공이 아니라 흐린다
    assert (payload["protagonist_person_ids"], payload["protagonist_track_ids"]) == ([], ["t1", "t3"])
    res = client.post(f"{PROJECTS}/{project_id}/persons/split", json={"track_ids": ["t1"]})
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"


def test_reset_persons_undoes_split(client, storage):
    project_id = to_tracked_protagonist(client, storage)
    client.post(f"{PROJECTS}/{project_id}/persons/split", json={"track_ids": ["t2"]})
    res = client.post(f"{PROJECTS}/{project_id}/persons/reset")
    assert res.status_code == 200 and _ids(res) == ["p1", "p2"]
    assert [t["track_id"] for t in res.json()["persons"][0]["members"][0]["tracks"]] == ["t1", "t2", "t3"]
    assert res.json()["persons"][0]["thumbnail_url"].endswith("/persons/p1.jpg")


def test_split_person_errors(client, storage, db_session):
    from tests.integration.editing.conftest import login

    old = to_awaiting_protagonist(client, storage)  # 트랙 목록이 없는 예전 작업자 결과
    res = client.post(f"{PROJECTS}/{old}/persons/split", json={"track_ids": ["t1"]})
    assert res.status_code == 409 and res.json()["error"] == "TracksUnavailable"

    project_id = to_tracked_protagonist(client, storage)
    url = f"{PROJECTS}/{project_id}/persons/split"
    res = client.post(url, json={"track_ids": ["t1", "nope"]})
    assert res.status_code == 422 and res.json()["error"] == "UnknownTrack"
    for body in ({"track_ids": ["t4"]}, {"track_ids": ["t1", "t1"]}, {"track_ids": ["t3"]}, {"track_ids": ["t1", "t4"]}):
        res = client.post(url, json=body)
        assert res.status_code == 422 and res.json()["error"] == "InvalidValue", body
    for body in ({}, {"track_ids": []}, {"track_ids": [""]}, {"track_ids": ["t" * 101]},
                 {"track_ids": ["t1"] * 2001}, {"track_ids": ["t1"], "extra": 1}):
        assert client.post(url, json=body).status_code == 422
    login(client, db_session, uuid4())  # 다른 사용자
    res = client.post(url, json={"track_ids": ["t2"]})
    assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def test_confirm_with_duplicate_segment_ids_is_422(client, storage):
    project_id = to_awaiting_protagonist(client, storage)
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    complete(client, storage, claim(client), {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x"}]})
    res = client.post(f"{PROJECTS}/{project_id}/transcript/confirm",
                      json={"edits": [{"segment_id": "s1", "text": "a"}, {"segment_id": "s1", "text": "b"}]})
    assert res.status_code == 422 and res.json()["error"] == "InvalidValue"


def test_get_project_reaps_expired_exhausted_job(client, storage, clock):
    project_id = create_uploaded_project(client, storage)
    for worker in ("w1", "w2"):  # max_attempts=2
        claim(client, worker)
        clock.advance(SETTINGS.job_lease_seconds)
    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "failed" and project["failure_code"] == "lease_expired"
    assert project["failed_stage"] == "preprocess"
    assert project["failure_reason"] == "preprocess 단계 처리 시간이 초과되었습니다"


def test_retry_failed_project_requeues_same_stage(client, storage):
    project_id = create_uploaded_project(client, storage)
    res = client.post(f"{PROJECTS}/{project_id}/retry")
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"

    job = claim(client)
    client.post(f"{JOBS}/{job['job_id']}/fail", json={"worker_id": "w1", "error": "x"}, headers=AUTH)
    res = client.post(f"{PROJECTS}/{project_id}/retry")
    assert res.status_code == 200
    assert res.json()["status"] == "preprocessing" and res.json()["failure_code"] is None
    assert res.json()["failed_stage"] is None
    again = claim(client)
    assert again["kind"] == "preprocess" and again["job_id"] != job["job_id"]


def test_issue_upload_url_only_while_awaiting_upload(client, storage):
    created = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    project_id = created.json()["project"]["id"]
    res = client.post(f"{PROJECTS}/{project_id}/upload-url")
    assert res.status_code == 200
    assert res.json()["upload_url"] == f"https://fake/put/projects/{project_id}/source"
    assert res.json()["upload_headers"] == {"Content-Type": "video/mp4"}
    assert res.json()["project"] == created.json()["project"]

    storage.sizes[f"projects/{project_id}/source"] = 100
    client.post(f"{PROJECTS}/{project_id}/upload-complete")
    res = client.post(f"{PROJECTS}/{project_id}/upload-url")
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"


def test_validation_errors_use_common_body_without_input(client):
    res = client.post(PROJECTS, json={"filename": "secret" * 50, "content_type": "video/mp4", "size_bytes": 1})
    assert res.status_code == 422
    body = res.json()
    assert body["error"] == "ValidationError"
    assert body["detail"] and all("input" not in e for e in body["detail"])
    assert body["detail"][0]["loc"] == ["body", "filename"]
    assert "secret" not in res.text


def test_too_many_transcript_edits_is_422(client, storage):
    edits = [{"segment_id": f"s{i}", "text": ""} for i in range(5001)]
    res = client.post(f"{PROJECTS}/{uuid4()}/transcript/confirm", json={"edits": edits})
    assert res.status_code == 422 and res.json()["error"] == "ValidationError"


def test_storage_failure_is_503(client, storage):
    def broken_head(key):
        raise StorageUnavailable("저장소 오류")

    created = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    storage.head = broken_head
    res = client.post(f"{PROJECTS}/{created.json()['project']['id']}/upload-complete")
    assert res.status_code == 503 and res.json() == {"error": "StorageUnavailable", "detail": "저장소 오류"}


def test_r2_unconfigured_returns_404_for_missing_and_503_when_storage_needed(client, overrides, monkeypatch):
    """R2 설정이 비어 있어도 저장소가 필요 없는 요청은 정상 응답하고, 필요한 요청만 503이다."""
    from apps.editing.dependencies import editing_dependencies as deps
    from core.matrix.grid_keymaker_secret_manager import Settings

    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None, database_url="x"))
    deps.get_object_storage.cache_clear()
    del overrides[deps.get_object_storage]
    try:
        assert client.get(f"{PROJECTS}/{uuid4()}").status_code == 404
        res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
        assert res.status_code == 503 and res.json()["error"] == "StorageUnavailable"
    finally:
        deps.get_object_storage.cache_clear()


def test_retry_is_limited_per_project_with_429(client, storage):
    """사용자 재시도는 프로젝트마다 3번까지다. 넘으면 429와 다시 올리라는 문구(G-1)."""
    project_id = create_uploaded_project(client, storage)
    assert client.get(f"{PROJECTS}/{project_id}").json()["retries_left"] == 3
    for left in (2, 1, 0):
        job = claim(client)
        client.post(f"{JOBS}/{job['job_id']}/fail", json={"worker_id": "w1", "error": "x"}, headers=AUTH)
        res = client.post(f"{PROJECTS}/{project_id}/retry")
        assert res.status_code == 200 and res.json()["retries_left"] == left
    job = claim(client)
    client.post(f"{JOBS}/{job['job_id']}/fail", json={"worker_id": "w1", "error": "x"}, headers=AUTH)
    res = client.post(f"{PROJECTS}/{project_id}/retry")
    assert res.status_code == 429
    assert set(res.json()) == {"error", "detail"} and res.json()["error"] == "RetryLimitExceeded"
    assert "영상" in res.json()["detail"]
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "failed"


def test_public_requests_reject_unknown_fields(client, storage):
    """공개 요청 모델은 모르는 키를 거부한다(G-11)."""
    body = {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 1, "status": "done"}
    res = client.post(PROJECTS, json=body)
    assert res.status_code == 422 and res.json()["error"] == "ValidationError"
    project_id = to_awaiting_protagonist(client, storage)
    url = f"{PROJECTS}/{project_id}/protagonist"
    assert client.post(url, json={"person_ids": ["p1"], "extra": 1}).status_code == 422
    assert client.post(url, json={"person_ids": ["p1"]}).status_code == 200
    complete(client, storage, claim(client), {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x"}]})
    url = f"{PROJECTS}/{project_id}/transcript/confirm"
    assert client.post(url, json={"edits": [], "extra": 1}).status_code == 422
    assert client.post(url, json={"edits": [{"segment_id": "s1", "text": "a", "start": 0}]}).status_code == 422
    assert client.post(url, json={"edits": [{"segment_id": "s1", "text": "a"}]}).status_code == 200


def test_actual_422_bodies_match_declared_schema(client):
    """OpenAPI에 선언한 422 스키마가 실제 본문과 맞는지 모델로 확인한다(G-2)."""
    from apps.editing.adapter.inbound.api.schemas.error_schemas import ErrorResponse, ValidationErrorResponse

    for res in (
        client.get(f"{PROJECTS}/not-a-uuid"),
        client.post(PROJECTS, json={"filename": "", "content_type": "video/mp4", "size_bytes": 0}),
        client.post(PROJECTS, content=b"{bad json", headers={"Content-Type": "application/json"}),
    ):
        assert res.status_code == 422
        body = ValidationErrorResponse.model_validate(res.json())
        assert body.error == "ValidationError" and isinstance(body.detail, list)
    res = client.post(PROJECTS, json={"filename": "a.txt", "content_type": "text/plain", "size_bytes": 1})
    assert res.status_code == 422 and isinstance(ValidationErrorResponse.model_validate(res.json()).detail, str)
    ErrorResponse.model_validate(client.get(f"{PROJECTS}/{uuid4()}").json())


def test_error_detail_does_not_echo_request_values(client, storage):
    """오류 문구에 요청 값(id, MIME, 인물·세그먼트 id)을 되돌려 주지 않는다(G-11)."""
    missing = str(uuid4())
    res = client.get(f"{PROJECTS}/{missing}")
    assert res.status_code == 404 and missing not in res.text
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "text/evil-mime", "size_bytes": 1})
    assert res.status_code == 422 and "evil-mime" not in res.text
    project_id = to_awaiting_protagonist(client, storage)
    res = client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["evil-person"]})
    assert res.status_code == 422 and "evil-person" not in res.text


def test_projects_require_login(anonymous):
    res = anonymous.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100})
    assert res.status_code == 401 and res.json()["error"] == "Unauthenticated"
    assert anonymous.get(f"{PROJECTS}/{uuid4()}").status_code == 401


def test_other_users_project_is_not_found(client, storage, db_session):
    from tests.integration.editing.conftest import login

    project_id = create_uploaded_project(client, storage)
    login(client, db_session, uuid4())  # 다른 사용자로 바꾼다
    for res in (
        client.get(f"{PROJECTS}/{project_id}"),
        client.get(f"{PROJECTS}/{project_id}/shorts"),
        client.post(f"{PROJECTS}/{project_id}/retry"),
    ):
        assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def _awaiting_review(client, storage) -> str:
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "speech", "persons": [
        {"person_id": "p1", "thumbnail_name": "persons/p1.jpg"}]})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
    complete(client, storage, claim(client), {"transcript": [{"segment_id": "s1", "start": 0, "end": 1, "text": "x"}]})
    return project_id


def _confirm(client, project_id, end_card):
    return client.post(f"{PROJECTS}/{project_id}/transcript/confirm", json={"edits": [], "end_card": end_card})


def test_end_card_reaches_plan_payload_trimmed(client, storage):
    project_id = _awaiting_review(client, storage)
    res = _confirm(client, project_id, {"channel_name": "  내 채널 ", "video_url": "https://youtu.be/x"})
    assert res.status_code == 200
    assert claim(client)["payload"]["end_card"] == {"channel_name": "내 채널", "video_url": "https://youtu.be/x"}


def test_end_card_blank_channel_is_none(client, storage):
    project_id = _awaiting_review(client, storage)
    assert _confirm(client, project_id, {"channel_name": "  ", "video_url": ""}).status_code == 200
    assert claim(client)["payload"]["end_card"] == {"channel_name": None, "video_url": None}


def test_end_card_rejects_javascript_url(client, storage):
    project_id = _awaiting_review(client, storage)
    for bad in ["javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,x", "ftp://a.com/x",
                "https://", "http://[", "https://a.com:abc/x", "https://a.com/ x", "https://a.com/x\ny", "https://" + "a" * 200 + ".com"]:
        assert _confirm(client, project_id, {"video_url": bad}).status_code == 422, bad
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "awaiting_transcript_review"


def test_end_card_channel_over_30_rejected(client, storage):
    project_id = _awaiting_review(client, storage)
    assert _confirm(client, project_id, {"channel_name": "가" * 31}).status_code == 422
    assert _confirm(client, project_id, {"channel_name": "가" * 30}).status_code == 200


def test_end_card_channel_with_emoji_or_control_chars_rejected(client, storage):
    project_id = _awaiting_review(client, storage)
    for bad in ["채널😀", "a\nb", "a\x00b"]:
        assert _confirm(client, project_id, {"channel_name": bad}).status_code == 422, bad


# 훅 제목 고치기


def _done_with_two_shorts(client, storage) -> str:
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": [], "blur_enabled": False})
    complete(client, storage, claim(client), {"transcript": []})
    def edl(start, end):
        return {"version": 1, "cuts": [{"start": start, "end": end}], "hook_title": "때렸으면"}

    complete(client, storage, claim(client), {"shorts": [
        {"short_id": "sh1", "title": "t1", "style": "full_subtitle", "start": 0, "end": 2, "edl": edl(0, 2)},
        {"short_id": "sh2", "title": "t2", "style": "highlight", "start": 2, "end": 4, "edl": edl(2, 4)},
    ]})
    complete(client, storage, claim(client), {"outputs": [
        {"short_id": "sh1", "output_name": "shorts/sh1.mp4"}, {"short_id": "sh2", "output_name": "shorts/sh2.mp4"},
    ]})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"
    return project_id


def _no_job(client) -> bool:
    return client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers=AUTH).status_code == 204


def _hook(client, project_id, short_id="sh2", **body):
    return client.post(f"{PROJECTS}/{project_id}/shorts/{short_id}/hook-title", json=body)


def test_edit_hook_title_rerenders_that_short_only(client, storage):
    project_id = _done_with_two_shorts(client, storage)
    shorts = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
    assert [s["hook_title"] for s in shorts] == ["때렸으면", "때렸으면"]

    res = _hook(client, project_id, hook_title="  떼쓰면 ")
    assert res.status_code == 200 and res.json()["status"] == "rendering"
    job = claim(client)
    assert job["kind"] == "render"
    assert set(job["payload"]) == {"protagonist_person_ids", "protagonist_track_ids", "blur_enabled", "shorts"}
    [short] = job["payload"]["shorts"]
    assert short["short_id"] == "sh2" and short["edl"]["hook_title"] == "떼쓰면"
    assert _no_job(client)

    complete(client, storage, job, {"outputs": [{"short_id": "sh2", "output_name": "shorts/sh2.mp4"}]})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"
    shorts = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
    assert [s["hook_title"] for s in shorts] == ["때렸으면", "떼쓰면"]


def test_failed_rerender_keeps_previous_result_and_marks_it(client, storage):
    project_id = _done_with_two_shorts(client, storage)
    before = client.get(f"{PROJECTS}/{project_id}").json()
    assert before["rerender_failed_at"] is None
    assert _hook(client, project_id, hook_title="떼쓰면").json()["status"] == "rendering"
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/fail", json={"worker_id": "w1", "error": "ffmpeg 오류"}, headers=AUTH)
    assert res.status_code == 204

    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "done" and project["rerender_failed_at"] is not None
    assert project["failure_code"] is None and project["retries_left"] == before["retries_left"]
    shorts = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
    assert [s["hook_title"] for s in shorts] == ["때렸으면", "때렸으면"]  # 예전 영상과 맞는 예전 제목
    assert all(s["download_url"] for s in shorts)

    assert _hook(client, project_id, hook_title="떼쓰면").json()["rerender_failed_at"] is None  # 다시 고칠 수 있다


def test_edit_hook_title_same_value_creates_no_job(client, storage):
    project_id = _done_with_two_shorts(client, storage)
    res = _hook(client, project_id, hook_title="때렸으면")
    assert res.status_code == 200 and res.json()["status"] == "done"
    assert _no_job(client)


def test_edit_hook_title_validation_and_state(client, storage, db_session):
    other = _done_with_two_shorts(client, storage)
    project_id = _done_with_two_shorts(client, storage)
    for body in ({"hook_title": "가" * 41}, {"hook_title": "   "}, {"hook_title": ""}, {"hook_title": "a\x00"},
                 {"hook_title": "x", "extra": 1}, {}):
        assert _hook(client, project_id, **body).status_code == 422, body
    assert _hook(client, project_id, hook_title=" " + "가" * 40 + " ").status_code == 200
    res = _hook(client, project_id, hook_title="다시")
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"

    res = _hook(client, other, short_id="zz", hook_title="x")
    assert res.status_code == 422 and res.json()["error"] == "UnknownShort"

    from tests.integration.editing.conftest import login

    login(client, db_session, uuid4())
    res = _hook(client, other, hook_title="x")
    assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


# 자막 스타일 바꾸기


def _style(client, project_id, short_id="sh1", **body):
    return client.post(f"{PROJECTS}/{project_id}/shorts/{short_id}/style", json=body)


def test_edit_subtitle_style_rerenders_that_short_only(client, storage):
    project_id = _done_with_two_shorts(client, storage)
    shorts = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
    assert [s["style"] for s in shorts] == ["full_subtitle", "highlight"]

    res = _style(client, project_id, style="highlight")
    assert res.status_code == 200 and res.json()["status"] == "rendering"
    job = claim(client)
    assert job["kind"] == "render"
    assert set(job["payload"]) == {"protagonist_person_ids", "protagonist_track_ids", "blur_enabled", "shorts"}
    [short] = job["payload"]["shorts"]
    assert short["short_id"] == "sh1" and short["style"] == "highlight" and short["edl"]["hook_title"] == "때렸으면"
    assert _no_job(client)
    # 결과가 오기 전에는 예전 스타일
    assert [s["style"] for s in client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]] == [
        "full_subtitle", "highlight"]

    complete(client, storage, job, {"outputs": [{"short_id": "sh1", "output_name": "shorts/sh1.mp4"}]})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"
    shorts = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
    assert [s["style"] for s in shorts] == ["highlight", "highlight"]


def test_failed_style_rerender_keeps_previous_result(client, storage):
    project_id = _done_with_two_shorts(client, storage)
    before = client.get(f"{PROJECTS}/{project_id}").json()
    assert _style(client, project_id, style="highlight").json()["status"] == "rendering"
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/fail", json={"worker_id": "w1", "error": "ffmpeg 오류"}, headers=AUTH)
    assert res.status_code == 204

    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "done" and project["rerender_failed_at"] is not None
    assert project["failure_code"] is None and project["retries_left"] == before["retries_left"]
    shorts = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
    assert [s["style"] for s in shorts] == ["full_subtitle", "highlight"]  # 예전 영상과 맞는 예전 스타일
    assert all(s["download_url"] for s in shorts)


def test_edit_subtitle_style_same_value_creates_no_job(client, storage):
    project_id = _done_with_two_shorts(client, storage)
    res = _style(client, project_id, style="full_subtitle")
    assert res.status_code == 200 and res.json()["status"] == "done"
    assert _no_job(client)


def test_edit_subtitle_style_validation_and_state(client, storage, db_session):
    other = _done_with_two_shorts(client, storage)
    project_id = _done_with_two_shorts(client, storage)
    for body in ({"style": "bold"}, {"style": ""}, {"style": None}, {"style": "highlight", "extra": 1}, {}):
        assert _style(client, project_id, **body).status_code == 422, body
    assert _style(client, project_id, style="highlight").status_code == 200
    res = _style(client, project_id, short_id="sh2", style="full_subtitle")
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"

    res = _style(client, other, short_id="zz", style="highlight")
    assert res.status_code == 422 and res.json()["error"] == "UnknownShort"

    from tests.integration.editing.conftest import login

    login(client, db_session, uuid4())
    res = _style(client, other, style="highlight")
    assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def _create(client, filename: str) -> str:
    res = client.post(PROJECTS, json={"filename": filename, "content_type": "video/mp4", "size_bytes": 100})
    assert res.status_code == 201, res.text
    return res.json()["project"]["id"]


def test_list_projects_newest_first_with_pages_and_only_mine(client, clock, db_session):
    from tests.integration.editing.conftest import login

    login(client, db_session, uuid4())
    _create(client, "남의 것.mp4")
    login(client, db_session, OWNER)
    ids = []
    for i in range(3):
        clock.advance(60)
        ids.append(_create(client, f"{i}.mp4"))

    first = client.get(PROJECTS, params={"limit": 2})
    assert first.status_code == 200, first.text
    body = first.json()
    assert [p["id"] for p in body["projects"]] == [ids[2], ids[1]] and body["next_offset"] == 2
    assert set(body["projects"][0]) == {"id", "kind", "filename", "status", "failure_code", "shorts_count",
                                        "created_at", "updated_at"}
    assert body["projects"][0]["status"] == "awaiting_upload"
    rest = client.get(PROJECTS, params={"limit": 2, "offset": 2}).json()
    assert [p["id"] for p in rest["projects"]] == [ids[0]] and rest["next_offset"] is None
    assert "남의 것.mp4" not in client.get(PROJECTS).text


def test_list_projects_empty_requires_login_and_validates(client, db_session):
    from tests.integration.editing.conftest import login

    login(client, db_session, uuid4())
    assert client.get(PROJECTS).json() == {"projects": [], "next_offset": None}
    for params in ({"limit": 0}, {"limit": 51}, {"offset": -1}, {"offset": 10**20}, {"limit": "x"}):
        assert client.get(PROJECTS, params=params).status_code == 422
    client.cookies.clear()
    res = client.get(PROJECTS)
    assert res.status_code == 401 and res.json()["error"] == "Unauthenticated"


def test_list_projects_with_bearer_token(anonymous, db_session):
    """앱은 쿠키 없이 헤더로만 로그인한다."""
    from datetime import UTC, datetime

    from core.matrix.grid_zion_session_manager import create_session

    token = create_session(db_session, OWNER, datetime.now(UTC))
    res = anonymous.post(PROJECTS, json={"filename": "앱.mp4", "content_type": "video/mp4", "size_bytes": 100},
                         headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 201
    listed = anonymous.get(PROJECTS, headers={"Authorization": f"Bearer {token}"}).json()["projects"]
    assert [p["filename"] for p in listed] == ["앱.mp4"]
    assert anonymous.get(PROJECTS, headers={"Authorization": "Bearer forged"}).status_code == 401


def test_list_projects_shows_kind_and_finished_shorts_count(client, storage):
    """shorts_count는 결과 영상이 있는 숏폼 수(shorts API에서 download_url이 있는 수)다."""
    items = [{"filename": f"c{i}.mp4", "content_type": "video/mp4", "size_bytes": 100} for i in range(3)]
    photos = [{"filename": f"p{i}.jpg", "content_type": "image/jpeg", "size_bytes": 10} for i in range(3)]
    done = _done_with_two_shorts(client, storage)
    uploading = _create(client, "업로드 전.mp4")
    photo = client.post(f"{PROJECTS}/photo", json={"prompt": "홍보", "photos": photos[:1]}).json()["project"]["id"]
    travel = client.post(f"{PROJECTS}/travel", json={"prompt": "여행", "photos": photos}).json()["project"]["id"]
    diary = client.post(f"{PROJECTS}/diary", json={"style": "travel", "prompt": "여행", "items": items})
    vlog = client.post(f"{PROJECTS}/diary", json={"style": "vlog", "prompt": "", "items": items})

    listed = {p["id"]: p for p in client.get(PROJECTS).json()["projects"]}
    assert {pid: (p["kind"], p["shorts_count"]) for pid, p in listed.items()} == {
        done: ("video", 2), uploading: ("video", 0), photo: ("photo", 0), travel: ("travel", 0),
        diary.json()["project"]["id"]: ("travel_video", 0), vlog.json()["project"]["id"]: ("vlog", 0),
    }

    assert _hook(client, done, hook_title="새 제목").json()["status"] == "rendering"  # 다시 만드는 중에도 예전 영상은 남는다
    [again] = [p for p in client.get(PROJECTS).json()["projects"] if p["id"] == done]
    assert (again["status"], again["shorts_count"]) == ("rendering", 2)
    assert all(s["download_url"] for s in client.get(f"{PROJECTS}/{done}/shorts").json()["shorts"])


def test_list_projects_query_count_does_not_grow_with_items(client, db_session):
    from sqlalchemy import event

    statements: list[str] = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    def count_list_queries() -> int:
        statements.clear()
        event.listen(db_session.bind, "before_cursor_execute", record)
        try:
            assert client.get(PROJECTS).status_code == 200
        finally:
            event.remove(db_session.bind, "before_cursor_execute", record)
        return len(statements)

    _create(client, "0.mp4")
    one = count_list_queries()
    for i in range(1, 6):
        _create(client, f"{i}.mp4")
    assert len(client.get(PROJECTS).json()["projects"]) == 6
    assert count_list_queries() == one
