"""숏폼에 붙는 글(post): 값 객체, 작업자 결과 받기, 고치기, 목록, ORM 변환."""

import logging
from dataclasses import replace

import pytest
from pydantic import ValidationError

from apps.editing.adapter.outbound.orm_mappers.project_orm_mapper import to_entity, to_orm
from apps.editing.app.dtos.post import PostDto
from apps.editing.app.dtos.project_dtos import EditPostCommand
from apps.editing.app.use_cases.project_use_cases import EditPostService, ListShortsService
from apps.editing.domain.errors import InvalidStateTransition, InvalidValue, ProjectNotFound, UnknownShort
from apps.editing.domain.value_objects.post import Post, PostSection
from apps.editing.domain.value_objects.statuses import JobKind, ProjectStatus
from tests.pure.editing import test_photo_use_cases as photo
from tests.pure.editing import test_worker_use_cases as video
from tests.pure.editing.fakes import OWNER, SETTINGS, InMemoryShortFeedbackRepository

POST = {"title": "말차 라떼, 오늘부터", "caption": "직접 갈아 만든 말차예요", "hashtags": ["말차", "성수카페"],
        "body": None, "sections": None}
LONG_POST = {**POST, "body": "본문", "sections": [{"heading": "첫날", "text": "도착"}]}


# 값 객체

def test_post_keeps_values_as_tuples():
    post = Post("제목", "캡션", ["a", "b"], "본문", [PostSection("소제목", "글")])
    assert post.hashtags == ("a", "b") and post.sections == (PostSection("소제목", "글"),)
    assert hash(post)  # 불변 값


@pytest.mark.parametrize("kwargs", [
    {"title": ""}, {"title": "   "}, {"title": "가" * 41}, {"title": "a\x00"},
    {"caption": ""}, {"caption": " "}, {"caption": "가" * 301}, {"caption": "a\x00"},
    {"hashtags": ["a"] * 11}, {"hashtags": [""]}, {"hashtags": ["가" * 31]}, {"hashtags": ["#말차"]},
    {"hashtags": ["말차 라떼"]}, {"hashtags": ["a\x00"]}, {"hashtags": ["a\n"]},
    {"body": ""}, {"body": "가" * 3001}, {"body": "a\x00"},
    {"sections": []}, {"sections": [PostSection("h", "t")] * 11},
])
def test_invalid_post(kwargs):
    with pytest.raises(InvalidValue):
        Post(**{"title": "제목", "caption": "캡션", **kwargs})


@pytest.mark.parametrize("heading, text", [("", "t"), (" ", "t"), ("가" * 41, "t"), ("h", ""), ("h", "가" * 1001),
                                           ("h", "a\x00")])
def test_invalid_section(heading, text):
    with pytest.raises(InvalidValue):
        PostSection(heading, text)


@pytest.mark.parametrize("tag", ["a\x07", "a\x1b", "a\x7f", "a\x85", "a\u3000", "#a", "a b"])
def test_hashtag_rejects_control_space_and_hash(tag):
    with pytest.raises(InvalidValue):
        Post("제목", "캡션", [tag])
    with pytest.raises(ValidationError):
        PostDto.model_validate({**POST, "hashtags": [tag]})


def test_hashtag_allows_joined_emoji():
    """합성 이모지는 ZWJ(U+200D, Cf)로 잇는다. 제어 문자(Cc)만 막는다."""
    family = "가족\U0001f468\u200d\U0001f469\u200d\U0001f467"
    assert Post("제목", "캡션", [family]).hashtags == (family,)
    assert PostDto.model_validate({**POST, "hashtags": [family]}).hashtags == [family]


def test_post_limits_are_inclusive():
    Post("가" * 40, "가" * 300, ["가" * 30] * 10, "가" * 3000, [PostSection("가" * 40, "가" * 1000)] * 10)


def test_post_dto_checks_the_same_rules_as_domain():
    assert PostDto.model_validate(POST).to_post() == Post(POST["title"], POST["caption"], POST["hashtags"])
    for bad in ({**POST, "hashtags": ["#말차"]}, {**POST, "title": " "}, {**POST, "extra": 1},
                {**POST, "caption": "가" * 301}, {**POST, "hashtags": "말차"}):
        with pytest.raises(ValidationError):
            PostDto.model_validate(bad)
    assert PostDto.model_validate({"title": "t", "caption": "c", "hashtags": []}).body is None  # 선택 키


# 작업자 결과 받기

def _plan(env, shorts):
    project, claimed = video.to_stage(env, JobKind.PLAN)
    env.complete(claimed.job_id, {"shorts": shorts})
    return env.projects.get(project.id)


def test_plan_result_post_is_saved(env_video):
    a, b = video.SHORTS["shorts"]
    project = _plan(env_video, [{**a, "post": LONG_POST}, b])
    assert project.shorts[0].post == PostDto.model_validate(LONG_POST).to_post()
    assert project.shorts[1].post is None  # 옛 작업자처럼 키가 없으면 None
    assert project.status == ProjectStatus.RENDERING


@pytest.mark.parametrize("bad", [{**POST, "title": "가" * 41}, {**POST, "hashtags": ["#a"]}, {**POST, "x": 1},
                                 "글", {**POST, "caption": "a\x00"}])
def test_invalid_plan_post_is_dropped_and_logged(env_video, bad, caplog):
    a, b = video.SHORTS["shorts"]
    with caplog.at_level(logging.WARNING):
        project = _plan(env_video, [{**a, "post": bad}, {**b, "post": POST}])
    assert project.status == ProjectStatus.RENDERING  # 글 때문에 작업이 실패하지 않는다
    assert project.shorts[0].post is None and project.shorts[1].post is not None
    assert "post" in caplog.text
    assert "\x00" not in caplog.text and "가" * 41 not in caplog.text  # 받은 글 원문은 남기지 않는다


def test_unknown_keys_in_dropped_post_are_masked_in_log(env_video, caplog):
    a, b = video.SHORTS["shorts"]
    bad = {**LONG_POST, "secret_key_name": 1, "sections": [{"heading": "h", "text": "t", "other_key": 2}]}
    with caplog.at_level(logging.WARNING):
        project = _plan(env_video, [{**a, "post": bad}, b])
    assert project.shorts[0].post is None
    assert "secret_key_name" not in caplog.text and "other_key" not in caplog.text  # 모르는 키 이름은 가린다
    assert "'?'" in caplog.text and "extra_forbidden" in caplog.text and "sections" in caplog.text


def test_compose_result_post_is_saved_and_invalid_one_is_dropped(env_photo):
    project = env_photo.uploaded(photo.THREE)
    env_photo.complete(env_photo.claim().job_id, {"storyboard": photo.storyboard(), "post": POST})
    assert env_photo.projects.get(project.id).shorts[0].post.title == POST["title"]

    other = photo.Env()
    project = other.uploaded(photo.THREE)
    other.complete(other.claim().job_id, {"storyboard": photo.storyboard(), "post": {"title": ""}})
    project = other.projects.get(project.id)
    assert project.status == ProjectStatus.RENDERING and project.shorts[0].post is None


def test_rerender_keeps_post(env_video):
    a, b = video.SHORTS["shorts"]
    project = _plan(env_video, [{**a, "post": POST}, b])
    env_video.run(video.OUTPUTS)
    project = env_video.projects.get(project.id)
    rerender = project.edit_hook_title("a", "새 제목", env_video.clock.now())
    assert rerender.post == project.shorts[0].post
    project.record_render({"a": "out/a.mp4"}, env_video.clock.now(), edls={"a": rerender.edl})
    assert project.shorts[0].post.title == POST["title"]


# 고치기

def _done_video(env):
    a, b = video.SHORTS["shorts"]
    project = _plan(env, [{**a, "post": POST}, b])
    env.run(video.OUTPUTS)
    return env.projects.get(project.id)


def test_edit_post_replaces_whole_post_without_rerender(env_video):
    project = _done_video(env_video)
    owner = project.owner_id
    jobs_before = len(env_video.jobs.items)
    env_video.clock.advance(60)
    cmd = EditPostCommand(project_id=project.id, owner_id=owner, short_id="b",
                          post=PostDto.model_validate(LONG_POST))
    dto = EditPostService(env_video.projects, env_video.clock).execute(cmd)
    assert dto == PostDto.model_validate(LONG_POST)
    saved = env_video.projects.get(project.id)
    assert saved.status == ProjectStatus.DONE and len(env_video.jobs.items) == jobs_before  # 다시 만들지 않는다
    assert saved.shorts[1].post.body == "본문" and saved.shorts[0].post.title == POST["title"]
    assert saved.updated_at == env_video.clock.now()


def test_edit_post_rules(env_video):
    project = _done_video(env_video)
    service = EditPostService(env_video.projects, env_video.clock)
    post = PostDto.model_validate(POST)
    with pytest.raises(UnknownShort):
        service.execute(EditPostCommand(project_id=project.id, owner_id=project.owner_id, short_id="zz", post=post))
    with pytest.raises(ProjectNotFound):  # 남의 프로젝트는 없다고 답한다
        service.execute(EditPostCommand(project_id=project.id, owner_id=OWNER, short_id="a", post=post))

    project.edit_hook_title("a", "새 제목", env_video.clock.now())
    project._start_rerender(env_video.clock.now())  # 재렌더 중에도 예전 영상이 있어 글을 고칠 수 있다
    project.edit_post("a", post.to_post(), env_video.clock.now())

    planning, _ = video.to_stage(video.Env(), JobKind.PLAN)
    with pytest.raises(InvalidStateTransition):  # 결과가 아직 없다
        planning.edit_post("a", post.to_post(), env_video.clock.now())


def test_edit_post_lock_project(env_video):
    project = _done_video(env_video)
    env_video.projects.locked.clear()
    EditPostService(env_video.projects, env_video.clock).execute(
        EditPostCommand(project_id=project.id, owner_id=project.owner_id, short_id="a",
                        post=PostDto.model_validate(POST)))
    assert project.id in env_video.projects.locked


# 목록

def test_list_shorts_includes_post(env_video):
    project = _done_video(env_video)
    a, b = ListShortsService(env_video.projects, InMemoryShortFeedbackRepository(), env_video.storage,
                             SETTINGS).execute(project.id, project.owner_id)
    assert a.post == PostDto.model_validate(POST) and b.post is None


# ORM 변환

def test_orm_round_trip_keeps_post_and_old_rows_read_as_none(env_video):
    project = _done_video(env_video)
    row = to_orm(project)
    assert row.shorts[0]["post"] == POST and "post" not in row.shorts[1]  # 없으면 키를 두지 않는다(예전 모양)
    assert to_entity(row).shorts == project.shorts

    long = replace(project.shorts[1], post=PostDto.model_validate(LONG_POST).to_post())
    project._shorts = (project.shorts[0], long)
    assert to_entity(to_orm(project)).shorts[1].post == long.post


@pytest.fixture
def env_video():
    return video.Env()


@pytest.fixture
def env_photo():
    return photo.Env()

