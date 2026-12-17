"""AI 개선 동의: 업로드할 때 선택하고(기본 꺼짐) 나중에 끌 수 있다(결정 2026-12-17)."""

from uuid import uuid4

from tests.integration.editing.conftest import PROJECTS

VIDEO = {"filename": "a.mp4", "content_type": "video/mp4", "size_bytes": 100}


def test_create_without_consent_is_off(client):
    project = client.post(PROJECTS, json=VIDEO).json()["project"]
    assert project["training_consent"] is False and project["training_consent_at"] is None
    assert project["training_consent_withdrawn_at"] is None


def test_create_with_consent_then_withdraw(client):
    res = client.post(PROJECTS, json={**VIDEO, "training_consent": True})
    assert res.status_code == 201, res.text
    project = res.json()["project"]
    assert project["training_consent"] is True and project["training_consent_at"] is not None

    res = client.put(f"{PROJECTS}/{project['id']}/training-consent", json={"consent": False})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["training_consent"] is False and body["training_consent_at"] == project["training_consent_at"]
    assert body["training_consent_withdrawn_at"] is not None
    assert client.get(f"{PROJECTS}/{project['id']}").json()["training_consent"] is False


def test_training_consent_validation_and_not_found(client):
    pid = client.post(PROJECTS, json=VIDEO).json()["project"]["id"]
    assert client.put(f"{PROJECTS}/{pid}/training-consent", json={}).status_code == 422
    assert client.put(f"{PROJECTS}/{pid}/training-consent", json={"consent": True, "x": 1}).status_code == 422
    assert client.put(f"{PROJECTS}/{uuid4()}/training-consent", json={"consent": True}).status_code == 404
    assert client.post(PROJECTS, json={**VIDEO, "training_consent": "maybe"}).status_code == 422
