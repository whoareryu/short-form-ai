"""작업자 API 테스트."""

from uuid import UUID, uuid4

import pytest

from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.dependencies.editing_dependencies import get_worker_token
from tests.integration.editing.conftest import AUTH, JOBS, PROJECTS, claim, complete, create_uploaded_project
from tests.pure.editing.fakes import SETTINGS


def test_missing_or_wrong_token_is_401(client):
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1"}).status_code == 401
    res = client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers={"X-Worker-Token": "wrong"})
    assert res.status_code == 401
    assert res.json() == {"error": "HTTPError", "detail": "작업자 토큰이 올바르지 않다"}


def test_empty_configured_token_always_401(client, overrides):
    overrides[get_worker_token] = lambda: ""
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers={"X-Worker-Token": ""}).status_code == 401
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1"}).status_code == 401


def test_claim_without_jobs_is_204(client):
    res = client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers=AUTH)
    assert res.status_code == 204 and res.content == b""


def test_claim_filters_kinds_and_rejects_unknown(client, storage):
    create_uploaded_project(client, storage)
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1", "kinds": ["render"]}, headers=AUTH).status_code == 204
    res = client.post(f"{JOBS}/claim", json={"worker_id": "w1", "kinds": ["bogus"]}, headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "ValidationError"
    res = client.post(f"{JOBS}/claim", json={"worker_id": "w1", "kinds": []}, headers=AUTH)
    assert res.status_code == 422  # 빈 목록은 아무 작업도 받지 못하므로 실수로 본다
    assert claim(client, kinds=["preprocess"])["kind"] == "preprocess"


def test_invalid_worker_requests_are_422(client):
    assert client.post(f"{JOBS}/claim", json={"worker_id": ""}, headers=AUTH).status_code == 422
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w" * 101}, headers=AUTH).status_code == 422
    job_id = uuid4()
    res = client.post(f"{JOBS}/{job_id}/fail", json={"worker_id": "w1", "error": ""}, headers=AUTH)
    assert res.status_code == 422
    res = client.post(f"{JOBS}/{job_id}/artifact-urls",
                      json={"worker_id": "w1", "put": ["a"] * 30, "get": ["b"] * 21}, headers=AUTH)
    assert res.status_code == 422


def test_unknown_job_is_404(client):
    res = client.post(f"{JOBS}/{uuid4()}/heartbeat", json={"worker_id": "w1"}, headers=AUTH)
    assert res.status_code == 404 and res.json()["error"] == "JobNotFound"


def test_heartbeat_extends_lease_and_other_worker_loses(client, storage, clock):
    create_uploaded_project(client, storage)
    job = claim(client)
    clock.advance(30)
    res = client.post(f"{JOBS}/{job['job_id']}/heartbeat", json={"worker_id": "w1"}, headers=AUTH)
    assert res.status_code == 200
    assert res.json()["lease_expires_at"] > job["lease_expires_at"]
    assert res.json()["source_url"] == job["source_url"]

    for action, body in [("heartbeat", {}), ("complete", {"result": {}}), ("fail", {"error": "x"})]:
        res = client.post(f"{JOBS}/{job['job_id']}/{action}", json={"worker_id": "w2", **body}, headers=AUTH)
        assert res.status_code == 409 and res.json()["error"] == "LeaseLost"


def test_invalid_result_is_422(client, storage):
    create_uploaded_project(client, storage)
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/complete",
                      json={"worker_id": "w1", "result": {"media_kind": "music"}}, headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "InvalidJobResult"


@pytest.mark.parametrize("cost", [-0.01, 1000.01, True, "0.1"])
def test_invalid_llm_cost_is_422_and_job_stays_running(client, storage, db_session, cost):
    """선택 키 llm_cost_usd(계약 4장)는 0~1000 수만. 문자열·불리언은 거절한다."""
    create_uploaded_project(client, storage)
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/complete", json={"worker_id": "w1", "result": {
        "media_kind": "speech", "persons": [], "llm_cost_usd": cost}}, headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "InvalidJobResult"
    assert db_session.get(JobOrm, UUID(job["job_id"])).status == "running"


def test_complete_stores_llm_cost_and_old_worker_without_key_stores_null(client, storage, db_session):
    """새 작업자는 비용을 보내고(정수도 받음), 옛 작업자는 키 없이 보내도 그대로 완료된다(하위 호환)."""
    project_id = create_uploaded_project(client, storage)
    old = claim(client)
    complete(client, storage, old, {"media_kind": "speech", "persons": []})  # 옛 작업자: 키 없음
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": []})
    new = claim(client)
    complete(client, storage, new, {"transcript": [], "llm_cost_usd": 0.01234})
    db_session.expire_all()
    assert db_session.get(JobOrm, UUID(old["job_id"])).llm_cost_usd is None
    assert db_session.get(JobOrm, UUID(new["job_id"])).llm_cost_usd == 0.0123  # Numeric(10,4)


def test_nul_in_worker_strings_is_422(client, storage):
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w\x00"}, headers=AUTH).status_code == 422
    create_uploaded_project(client, storage)
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/fail", json={"worker_id": "w1", "error": "a\x00"}, headers=AUTH)
    assert res.status_code == 422
    res = client.post(f"{JOBS}/{job['job_id']}/complete", json={"worker_id": "w1", "result": {
        "media_kind": "speech", "persons": [{"person_id": "p\x00", "thumbnail_name": "p1.jpg"}]}}, headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "InvalidJobResult"


def test_non_finite_number_in_raw_json_is_422(client, storage):
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "speech", "persons": []})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": []})
    job = claim(client)
    body = ('{"worker_id": "w1", "result": {"transcript": '
            '[{"segment_id": "s1", "start": 0, "end": Infinity, "text": "x"}]}}')
    res = client.post(f"{JOBS}/{job['job_id']}/complete", content=body,
                      headers={**AUTH, "Content-Type": "application/json"})
    assert res.status_code == 422 and res.json()["error"] == "InvalidJobResult"


def test_plan_with_subtitle_beyond_output_is_422(client, storage):
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": []})
    complete(client, storage, claim(client), {"transcript": []})
    job = claim(client)
    assert job["kind"] == "plan"
    edl = {"version": 1, "cuts": [{"start": 0, "end": 2}], "subtitles": [{"start": 1, "end": 3, "text": "x"}]}
    res = client.post(f"{JOBS}/{job['job_id']}/complete", json={"worker_id": "w1", "result": {"shorts": [
        {"short_id": "sh1", "title": "t", "style": "full_subtitle", "start": 0, "end": 2, "edl": edl}]}},
        headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "InvalidJobResult"


def test_retryable_fail_requeues_then_final_fail_fails_project(client, storage, clock):
    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/fail",
                      json={"worker_id": "w1", "error": "일시 오류", "retryable": True}, headers=AUTH)
    assert res.status_code == 204
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "preprocessing"

    assert client.post(f"{JOBS}/claim", json={"worker_id": "w2"}, headers=AUTH).status_code == 204  # 대기 중
    clock.advance(SETTINGS.retry_backoff_seconds)
    again = claim(client, worker_id="w2")
    assert again["job_id"] == job["job_id"] and again["attempt"] == 2
    res = client.post(f"{JOBS}/{job['job_id']}/fail",
                      json={"worker_id": "w2", "error": "또 오류", "retryable": True}, headers=AUTH)
    assert res.status_code == 204

    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "failed" and project["failure_code"] == "job_failed"
    assert project["failure_reason"] == "preprocess 단계 처리에 실패했습니다"  # 작업자 오류 원문은 숨긴다
    assert client.post(f"{JOBS}/claim", json={"worker_id": "w1"}, headers=AUTH).status_code == 204


def test_fail_with_source_too_long_reason_is_final(client, storage):
    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    bad = client.post(f"{JOBS}/{job['job_id']}/fail",
                      json={"worker_id": "w1", "error": "x", "reason": "unknown"}, headers=AUTH)
    assert bad.status_code == 422
    res = client.post(f"{JOBS}/{job['job_id']}/fail",
                      json={"worker_id": "w1", "error": "원본 길이 4000초", "reason": "source_too_long"}, headers=AUTH)
    assert res.status_code == 204
    project = client.get(f"{PROJECTS}/{project_id}").json()
    assert project["status"] == "failed" and project["failure_code"] == "source_too_long"
    assert project["failure_reason"] == "영상이 너무 길어요. 60분 이하 영상을 올려 주세요"
    assert project["retries_left"] == 0
    assert client.post(f"{PROJECTS}/{project_id}/retry").status_code == 409


def test_artifact_urls(client, storage):
    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    url = f"{JOBS}/{job['job_id']}/artifact-urls"
    res = client.post(url, json={"worker_id": "w1", "put": ["thumbs/p1.jpg"], "get": ["x.json"]}, headers=AUTH)
    assert res.status_code == 200
    base = f"projects/{project_id}/artifacts"
    assert res.json() == {
        "put": {"thumbs/p1.jpg": f"https://fake/put/{base}/thumbs/p1.jpg"},
        "get": {"x.json": f"https://fake/get/{base}/x.json"},
    }

    res = client.post(url, json={"worker_id": "w1", "put": ["../source"]}, headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "InvalidArtifactName"
    res = client.post(url, json={"worker_id": "w2", "get": ["x.json"]}, headers=AUTH)
    assert res.status_code == 409

    complete(client, storage, job, {"media_kind": "silent", "persons": []})
    res = client.post(url, json={"worker_id": "w1", "get": ["x.json"]}, headers=AUTH)
    assert res.status_code == 409


def test_complete_after_lease_expired_and_resend_is_idempotent(client, storage, clock):
    project_id = create_uploaded_project(client, storage)
    job = claim(client)
    clock.advance(SETTINGS.job_lease_seconds + 5)  # 리스 만료, 아직 아무도 가져가지 않았다
    result = {"media_kind": "silent", "persons": []}
    complete(client, storage, job, result)
    complete(client, storage, job, result)  # 재전송도 204
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "awaiting_protagonist"
    res = client.post(f"{JOBS}/{job['job_id']}/complete", json={"worker_id": "w2", "result": result}, headers=AUTH)
    assert res.status_code == 409 and "succeeded" in res.json()["detail"]


def test_complete_with_missing_artifact_is_422(client, storage):
    create_uploaded_project(client, storage)
    job = claim(client)
    res = client.post(f"{JOBS}/{job['job_id']}/complete", json={"worker_id": "w1", "result": {
        "media_kind": "speech", "persons": [{"person_id": "p1", "thumbnail_name": "persons/p1.jpg"}]}}, headers=AUTH)
    assert res.status_code == 422 and res.json()["error"] == "InvalidJobResult"
    assert "persons/p1.jpg" in res.json()["detail"]
