"""숏폼 평가·다운로드 기록 API."""

from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from tests.integration.editing.conftest import PROJECTS, claim, complete, create_uploaded_project, login


def _done(client, storage) -> str:
    project_id = create_uploaded_project(client, storage)
    complete(client, storage, claim(client), {"media_kind": "silent", "persons": []})
    client.post(f"{PROJECTS}/{project_id}/protagonist", json={"person_ids": [], "blur_enabled": False})
    complete(client, storage, claim(client), {"transcript": []})
    def edl(start, end):
        return {"version": 1, "cuts": [{"start": start, "end": end}], "hook_title": "때렸으면"}

    complete(client, storage, claim(client), {"shorts": [
        {"short_id": "sh1", "title": "t1", "style": "full_subtitle", "start": 0, "end": 2, "edl": edl(0, 2)},
        {"short_id": "sh2", "title": "t2", "style": "full_subtitle", "start": 2, "end": 4, "edl": edl(2, 4)},
    ]})
    complete(client, storage, claim(client), {"outputs": [
        {"short_id": "sh1", "output_name": "shorts/sh1.mp4"}, {"short_id": "sh2", "output_name": "shorts/sh2.mp4"},
    ]})
    assert client.get(f"{PROJECTS}/{project_id}").json()["status"] == "done"
    return project_id


def _put(client, project_id, short_id="sh1", **body):
    return client.put(f"{PROJECTS}/{project_id}/shorts/{short_id}/feedback", json=body)


def _shorts(client, project_id) -> dict:
    return {s["short_id"]: s for s in client.get(f"{PROJECTS}/{project_id}/shorts").json()["shorts"]}


def _row(db_session, project_id, short_id="sh1"):
    return db_session.execute(text(
        "SELECT rating, reasons, note, output_name, rendered_at, created_at, updated_at "
        "FROM editing_short_feedback WHERE project_id = :p AND short_id = :s"),
        {"p": project_id, "s": short_id}).one_or_none()


def test_submit_feedback_and_see_it_in_shorts(client, storage, clock, db_session):
    project_id = _done(client, storage)
    assert all(s["feedback"] is None for s in _shorts(client, project_id).values())

    res = _put(client, project_id, rating="bad", reasons=["bad_cut", "boring"], note="  컷이 튀어요 ")
    assert res.status_code == 200, res.text
    assert res.json() == {"rating": "bad", "reasons": ["bad_cut", "boring"], "note": "컷이 튀어요",
                          "updated_at": clock.now().isoformat().replace("+00:00", "Z")}
    shorts = _shorts(client, project_id)
    assert shorts["sh1"]["feedback"] == res.json() and shorts["sh2"]["feedback"] is None

    row = _row(db_session, project_id)
    assert row.rating == "bad" and row.reasons == ["bad_cut", "boring"] and row.note == "컷이 튀어요"
    assert row.output_name == "shorts/sh1.mp4" and row.rendered_at == clock.now()  # 어느 렌더에 대한 평가인지


def test_submit_again_overwrites(client, storage, clock, db_session):
    project_id = _done(client, storage)
    assert _put(client, project_id, rating="bad", reasons=["other"], note="별로").status_code == 200
    first = _row(db_session, project_id)
    clock.advance(60)
    res = _put(client, project_id, rating="good")
    assert res.status_code == 200
    assert res.json()["rating"] == "good" and res.json()["reasons"] == [] and res.json()["note"] is None
    row = _row(db_session, project_id)
    assert row.created_at == first.created_at and row.updated_at == first.updated_at + timedelta(seconds=60)
    count = db_session.execute(text("SELECT count(*) FROM editing_short_feedback WHERE project_id = :p"),
                               {"p": project_id}).scalar_one()
    assert count == 1


def test_delete_feedback(client, storage, db_session):
    project_id = _done(client, storage)
    _put(client, project_id, rating="good")
    res = client.delete(f"{PROJECTS}/{project_id}/shorts/sh1/feedback")
    assert res.status_code == 204
    assert _row(db_session, project_id) is None
    assert _shorts(client, project_id)["sh1"]["feedback"] is None
    assert client.delete(f"{PROJECTS}/{project_id}/shorts/sh1/feedback").status_code == 204  # 없어도 성공


def test_invalid_feedback_is_422(client, storage):
    project_id = _done(client, storage)
    for body in ({"rating": "bad", "reasons": ["ugly"]}, {"rating": "meh"}, {},
                 {"rating": "good", "reasons": ["bad_cut"]},  # 좋아요에는 이유가 없다
                 {"rating": "bad", "reasons": ["other", "other"]},
                 {"rating": "bad", "note": "가" * 301}, {"rating": "bad", "note": "a\x00"},
                 {"rating": "good", "extra": 1}):
        assert _put(client, project_id, **body).status_code == 422, body
    assert _put(client, project_id, rating="bad", note="가" * 300).status_code == 200


def test_unknown_short_and_other_users_project(client, storage, db_session):
    project_id = _done(client, storage)
    res = _put(client, project_id, short_id="zz", rating="good")
    assert res.status_code == 422 and res.json()["error"] == "UnknownShort"  # 훅 제목·스타일과 같은 답
    assert _put(client, str(uuid4()), rating="good").status_code == 404

    login(client, db_session, uuid4())
    for res in (_put(client, project_id, rating="good"),
                client.delete(f"{PROJECTS}/{project_id}/shorts/sh1/feedback"),
                client.post(f"{PROJECTS}/{project_id}/shorts/sh1/download")):
        assert res.status_code == 404 and res.json()["error"] == "ProjectNotFound"


def test_feedback_needs_a_result(client, storage):
    project_id = create_uploaded_project(client, storage)  # 작업 중
    res = _put(client, project_id, rating="good")
    assert res.status_code == 409 and res.json()["error"] == "InvalidStateTransition"
    assert client.post(f"{PROJECTS}/{project_id}/shorts/sh1/download").status_code == 409


def test_feedback_while_rerendering_is_kept_after_new_render(client, storage, clock, db_session):
    project_id = _done(client, storage)
    first_render = clock.now()
    res = client.post(f"{PROJECTS}/{project_id}/shorts/sh1/hook-title", json={"hook_title": "떼쓰면"})
    assert res.json()["status"] == "rendering"
    assert _put(client, project_id, rating="bad", reasons=["bad_subtitle"]).status_code == 200  # 예전 영상 평가
    assert _row(db_session, project_id).rendered_at == first_render

    clock.advance(120)
    complete(client, storage, claim(client), {"outputs": [{"short_id": "sh1", "output_name": "shorts/sh1.mp4"}]})
    assert _shorts(client, project_id)["sh1"]["feedback"]["rating"] == "bad"  # 평가는 남는다
    _put(client, project_id, rating="good")
    assert _row(db_session, project_id).rendered_at == first_render + timedelta(seconds=120)  # 새 렌더


def test_record_download(client, storage, clock, db_session):
    project_id = _done(client, storage)
    first = clock.now()
    assert client.post(f"{PROJECTS}/{project_id}/shorts/sh1/download").status_code == 204
    clock.advance(30)
    assert client.post(f"{PROJECTS}/{project_id}/shorts/sh1/download").status_code == 204
    row = db_session.execute(text(
        "SELECT count, first_at, last_at FROM editing_short_downloads WHERE project_id = :p AND short_id = 'sh1'"),
        {"p": project_id}).one()
    assert (row.count, row.first_at, row.last_at) == (2, first, first + timedelta(seconds=30))
    res = client.post(f"{PROJECTS}/{project_id}/shorts/zz/download")
    assert res.status_code == 422 and res.json()["error"] == "UnknownShort"


def test_feedback_is_deleted_with_project(client, storage, db_session):
    project_id = _done(client, storage)
    _put(client, project_id, rating="good")
    client.post(f"{PROJECTS}/{project_id}/shorts/sh1/download")
    db_session.execute(text("DELETE FROM editing_projects WHERE id = :id"), {"id": UUID(project_id)})
    assert _row(db_session, project_id) is None
    assert db_session.execute(text("SELECT count(*) FROM editing_short_downloads WHERE project_id = :p"),
                              {"p": project_id}).scalar_one() == 0
