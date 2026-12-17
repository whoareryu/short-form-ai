"""숏폼 글(post): 작업자 결과 저장, 목록 조회, 고치기 API."""

from uuid import uuid4

from sqlalchemy import text

from tests.integration.editing.conftest import PROJECTS, claim, complete, create_uploaded_project, login
from tests.integration.editing.test_photo_api import PHOTOS, STORYBOARD

POST = {"title": "아이가 떼쓸 때", "caption": "오늘 배운 한마디", "hashtags": ["육아", "훈육"],
        "body": None, "sections": None}
DIARY = {"title": "성수 하루", "caption": "걷기 좋은 날", "hashtags": [], "body": "아침에 걸었다",
         "sections": [{"heading": "오전", "text": "카페에 갔다"}]}


def _done(client, storage, sh1_post=POST, sh2_post=None) -> str:
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": [], "blur_enabled": False})
    complete(client, storage, claim(client), {"transcript": []})

    def short(sid, start, end, post):
        s = {"short_id": sid, "title": sid, "style": "full_subtitle", "start": start, "end": end,
             "edl": {"version": 1, "cuts": [{"start": start, "end": end}], "hook_title": "훅"}}
        return s if post is None else {**s, "post": post}

    complete(client, storage, claim(client), {"shorts": [short("sh1", 0, 2, sh1_post), short("sh2", 2, 4, sh2_post)]})
    complete(client, storage, claim(client), {"outputs": [
        {"short_id": "sh1", "output_name": "shorts/sh1.mp4"}, {"short_id": "sh2", "output_name": "shorts/sh2.mp4"},
    ]})
    return project_id


def _shorts(client, project_id) -> dict:
    return {s["short_id"]: s for s in client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]}


def _put(client, project_id, body, short_id="sh1"):
    return client.put(f"{PROJECTS}/{project_id}/shorts/{short_id}/post", json=body)


def test_plan_post_is_saved_and_listed(client, storage, db_session):
    project_id = _done(client, storage)
    shorts = _shorts(client, project_id)
    assert shorts["sh1"]["post"] == POST and shorts["sh2"]["post"] is None
    raw = db_session.execute(text("SELECT shorts FROM editing_projects WHERE id = :id"), {"id": project_id}).scalar_one()
    assert raw[0]["post"] == POST and "post" not in raw[1]  # jsonb 안에 저장, 없으면 키가 없다


def test_invalid_post_from_worker_does_not_fail_the_job(client, storage):
    project_id = _done(client, storage, sh1_post={**POST, "title": "가" * 41}, sh2_post=POST)
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"
    shorts = _shorts(client, project_id)
    assert shorts["sh1"]["post"] is None and shorts["sh2"]["post"] == POST


def test_compose_post_is_saved(client, storage):
    pid = client.post(f"{PROJECTS}/photo", json={"prompt": "카페 소소 홍보", "photos": PHOTOS}).json()["project"]["id"]
    storage.sizes[f"projects/{pid}/artifacts/inputs/1.jpg"] = 10
    storage.sizes[f"projects/{pid}/artifacts/inputs/2.png"] = 20
    client.post(f"{PROJECTS}/{pid}/upload-complete")
    complete(client, storage, claim(client), {"storyboard": STORYBOARD, "post": POST})
    complete(client, storage, claim(client), {"outputs": [{"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}]})
    assert _shorts(client, pid)["promo-1"]["post"] == POST


def test_edit_post_replaces_it_without_rerender(client, storage, db_session):
    project_id = _done(client, storage)
    jobs = db_session.execute(text("SELECT count(*) FROM editing_jobs WHERE project_id = :id"),
                              {"id": project_id}).scalar_one()
    res = _put(client, project_id, DIARY, short_id="sh2")
    assert res.status_code == 200, res.text
    assert res.json() == DIARY
    shorts = _shorts(client, project_id)
    assert shorts["sh2"]["post"] == DIARY and shorts["sh1"]["post"] == POST
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"
    assert db_session.execute(text("SELECT count(*) FROM editing_jobs WHERE project_id = :id"),
                              {"id": project_id}).scalar_one() == jobs  # 재렌더 작업을 만들지 않는다


def test_invalid_post_edit_is_422(client, storage):
    project_id = _done(client, storage)
    for body in ({**POST, "title": "가" * 41}, {**POST, "caption": ""}, {**POST, "caption": "가" * 301}, {**POST, "hashtags": ["가"] * 11},
                 {**POST, "hashtags": ["가" * 31]}, {**POST, "hashtags": ["#육아"]}, {**POST, "body": "가" * 3001},
                 {**POST, "title": "a\x00"}, {**POST, "extra": 1}, {"title": "제목"}, {**POST, "title": "  "}):
        assert _put(client, project_id, body).status_code == 422, body
    assert _shorts(client, project_id)["sh1"]["post"] == POST  # 그대로
    res = _put(client, project_id, POST, short_id="zz")
    assert res.status_code == 422 and res.json()["error"] == "UnknownShort"


def test_edit_post_of_other_users_project_is_404(client, storage, db_session):
    project_id = _done(client, storage)
    assert _put(client, str(uuid4()), POST).status_code == 404
    login(client, db_session, uuid4())
    for res in (_put(client, project_id, DIARY), client.get(f"{PROJECTS}/{project_id}/shorts")):
        assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def test_edit_post_needs_a_result(client, storage):
    project_id = create_uploaded_project(client, storage)  # 작업 중
    res = _put(client, project_id, POST)
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"


def test_edit_post_needs_login(anonymous, storage):
    assert anonymous.put(f"{PROJECTS}/{uuid4()}/shorts/sh1/post", json=POST).status_code == 401
