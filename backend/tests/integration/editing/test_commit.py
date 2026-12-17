"""실제 get_session commit 확인."""

from datetime import UTC, datetime

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import text

from apps.editing.domain.errors import StorageUnavailable
from core.matrix.grid_oracle_database_manager import get_session_factory
from core.matrix.grid_zion_session_manager import SESSION_COOKIE, create_session, revoke_session
from main import app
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


@pytest.fixture
def client(migrated_database, overrides):
    """실제 get_session을 쓰고, commit한 세션으로 로그인한 클라이언트."""
    with get_session_factory().begin() as session:
        token = create_session(session, OWNER, datetime.now(UTC))
    client = TestClient(app)
    client.cookies.set(SESSION_COOKIE, token)
    yield client
    with get_session_factory().begin() as session:
        revoke_session(session, token)


def test_created_project_is_committed(client):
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


def test_heartbeat_lease_is_committed_when_storage_unavailable(client, storage, clock):
    """URL 발급이 실패해도 연장한 리스는 롤백되지 않는다."""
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


def test_merged_persons_are_committed(client, storage):
    """합친 인물은 다음 요청(새 세션)에서도 한 인물로 보이고, 주인공 id는 묶음 전부로 저장된다."""
    project_id = create_uploaded_project(client, storage)
    try:
        complete(client, storage, claim(client), {"media_kind": "speech", "persons": [
            {"person_id": p, "thumbnail_name": f"persons/{p}.jpg"} for p in ("p1", "p2", "p3")]})
        assert client.post(f"{PROJECTS}/{project_id}/persons/merge", json={"person_ids": ["p1", "p3"]}).status_code == 200
        assert [p["person_id"] for p in client.get(f"{PROJECTS}/{project_id}").json()["persons"]] == ["p1", "p2"]
        client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["p1"]})
        with get_session_factory().begin() as session:
            saved = session.execute(text("SELECT protagonist_person_ids FROM editing_projects WHERE id = :id"),
                                    {"id": project_id}).scalar_one()
        assert saved == ["p1", "p3"]
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_jobs WHERE project_id = :id"), {"id": project_id})
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})


def test_split_person_is_committed(client, storage):
    """나눈 인물과 트랙은 다음 요청(새 세션)에서도 보이고, 주인공은 나눈 인물 id로 저장되고 트랙 id로 나간다."""
    project_id = create_uploaded_project(client, storage)
    try:
        complete(client, storage, claim(client), tracked_persons_result())
        assert client.post(f"{PROJECTS}/{project_id}/persons/split", json={"track_ids": ["t2"]}).status_code == 200
        persons = client.get(f"{PROJECTS}/{project_id}").json()["persons"]
        assert [p["person_id"] for p in persons] == ["p1", "s1", "p2"]
        assert [t["track_id"] for t in persons[1]["members"][0]["tracks"]] == ["t2"]
        client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": ["s1"]})
        with get_session_factory().begin() as session:
            saved = session.execute(text("SELECT protagonist_person_ids FROM editing_projects WHERE id = :id"),
                                    {"id": project_id}).scalar_one()
        assert saved == ["s1"]
        payload = claim(client)["payload"]
        assert (payload["protagonist_person_ids"], payload["protagonist_track_ids"]) == ([], ["t2"])
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_jobs WHERE project_id = :id"), {"id": project_id})
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})


def test_feedback_and_download_are_committed(client, storage):
    from tests.integration.editing.conftest import complete

    project_id = create_uploaded_project(client, storage)
    try:
        complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
        client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": [], "blur_enabled": False})
        complete(client, storage, claim(client), {"transcript": []})
        complete(client, storage, claim(client), {"shorts": [
            {"short_id": "sh1", "title": "t", "style": "full_subtitle", "start": 0, "end": 2,
             "edl": {"version": 1, "cuts": [{"start": 0, "end": 2}]}}]})
        complete(client, storage, claim(client), {"outputs": [{"short_id": "sh1", "output_name": "shorts/sh1.mp4"}]})
        assert client.put(f"{PROJECTS}/{project_id}/shorts/sh1/feedback", json={"rating": "good"}).status_code == 200
        assert client.post(f"{PROJECTS}/{project_id}/shorts/sh1/download").status_code == 204
        [short] = client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]
        assert short["feedback"]["rating"] == "good"
        with get_session_factory().begin() as session:
            count = session.execute(text("SELECT count FROM editing_short_downloads WHERE project_id = :id"),
                                    {"id": project_id}).scalar_one()
        assert count == 1
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_jobs WHERE project_id = :id"), {"id": project_id})
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})


def test_training_consent_is_committed(client):
    res = client.post(PROJECTS, json={"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100,
                                      "training_consent": True})
    project_id = res.json()["project"]["id"]
    try:
        assert client.put(f"{PROJECTS}/{project_id}/training-consent", json={"consent": False}).status_code == 200
        with get_session_factory().begin() as session:
            saved = session.execute(text("SELECT training_consent, training_consent_at, training_consent_withdrawn_at "
                                         "FROM editing_projects WHERE id = :id"), {"id": project_id}).one()
        assert saved[0] is False and saved[1] is not None and saved[2] is not None
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})


def test_edited_post_is_committed(client, storage):
    project_id = create_uploaded_project(client, storage)
    post = {"title": "제목", "caption": "캡션", "hashtags": ["말차"], "body": None, "sections": None}
    try:
        complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
        client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": [], "blur_enabled": False})
        complete(client, storage, claim(client), {"transcript": []})
        complete(client, storage, claim(client), {"shorts": [
            {"short_id": "sh1", "title": "t", "style": "full_subtitle", "start": 0, "end": 2,
             "edl": {"version": 1, "cuts": [{"start": 0, "end": 2}]}}]})
        complete(client, storage, claim(client), {"outputs": [{"short_id": "sh1", "output_name": "shorts/sh1.mp4"}]})
        assert client.put(f"{PROJECTS}/{project_id}/shorts/sh1/post", json=post).status_code == 200
        with get_session_factory().begin() as session:
            shorts = session.execute(text("SELECT shorts FROM editing_projects WHERE id = :id"),
                                     {"id": project_id}).scalar_one()
        assert shorts[0]["post"] == post
    finally:
        with get_session_factory().begin() as session:
            session.execute(text("DELETE FROM editing_jobs WHERE project_id = :id"), {"id": project_id})
            session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": project_id})
