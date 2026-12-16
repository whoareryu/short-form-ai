"""사진 프로젝트(홍보 영상) 도메인 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import InvalidStateTransition, InvalidUpload, UploadIncomplete
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind, ProjectKind, ProjectStatus, SubtitleStyle

T0 = datetime(2026, 1, 1, tzinfo=UTC)
T1 = T0 + timedelta(minutes=1)
MAX = 15 * 1024 * 1024
TWO = [("a.jpg", "image/jpeg", 10), ("b.png", "image/png", 20)]


def new_photo(**kw) -> Project:
    base = dict(project_id=uuid4(), owner_id=uuid4(), prompt="카페 홍보", photos=TWO, max_photo_bytes=MAX, now=T0)
    return Project.create_photo(**{**base, **kw})


def planning_project() -> Project:
    p = new_photo()
    p.mark_photos_uploaded([10, 20], T1)
    p.start_composing(T1)
    return p


@pytest.mark.parametrize("kw", [
    {"photos": []},
    {"photos": [("a.jpg", "image/jpeg", 1)] * 6},
    {"photos": [("a.heic", "image/heic", 1)]},
    {"photos": [("a.jpg", "image/jpeg", MAX + 1)]},
    {"prompt": ""},
    {"prompt": "가" * 501},
])
def test_잘못된_입력은_거부한다(kw):
    with pytest.raises(InvalidUpload):
        new_photo(**kw)


def test_정상_생성():
    p = new_photo()
    assert p.kind == ProjectKind.PHOTO
    assert p.status == ProjectStatus.AWAITING_UPLOAD
    assert p.prompt == "카페 홍보"
    assert [x.name for x in p.photos] == ["inputs/1.jpg", "inputs/2.png"]
    assert (p.filename, p.content_type, p.size_bytes) == ("a.jpg", "image/*", 30)


def test_경계값은_허용한다():
    new_photo(prompt="가" * 500, photos=[("a.webp", "image/webp", MAX)] * 5)


def test_업로드_크기가_다르면_미완료():
    p = new_photo()
    with pytest.raises(UploadIncomplete):
        p.mark_photos_uploaded([10, None], T1)
    assert p.status == ProjectStatus.AWAITING_UPLOAD


def test_업로드부터_렌더링까지():
    p = new_photo()
    p.mark_photos_uploaded([10, 20], T1)
    assert p.status == ProjectStatus.UPLOADED
    p.start_composing(T1)
    assert p.status == ProjectStatus.PLANNING
    p.record_plan([Short("promo-1", 0, "", SubtitleStyle.HIGHLIGHT, 0, 16, {"hook_title": "x"})], T1)
    assert p.status == ProjectStatus.RENDERING


def test_compose_실패_후_재시도():
    p = planning_project()
    p.fail(FailureCode.JOB_FAILED, JobKind.COMPOSE, T1)
    assert p.retry(T1, 3) == JobKind.COMPOSE
    assert p.status == ProjectStatus.PLANNING


def test_영상_전용_전이는_사진에서_막힌다():
    p = new_photo()
    with pytest.raises(InvalidStateTransition):
        p.mark_uploaded(30, T1)
    p.mark_photos_uploaded([10, 20], T1)
    with pytest.raises(InvalidStateTransition):
        p.start_preprocessing(T1)


def test_영상_프로젝트는_사진_전이가_막힌다():
    v = Project.create(project_id=uuid4(), owner_id=uuid4(), filename="a.mp4", content_type="video/mp4",
                       size_bytes=5, max_size_bytes=10, now=T0)
    assert (v.kind, v.prompt, v.photos) == (ProjectKind.VIDEO, None, ())
    with pytest.raises(InvalidStateTransition):
        v.mark_photos_uploaded([5], T1)


def test_사진_프로젝트는_자막_스타일을_바꿀_수_없다():
    # promo_render는 숏폼 style을 쓰지 않는다. 바꿔도 영상이 그대로라 막는다
    p = planning_project()
    p.record_plan([Short("promo-1", 0, "", SubtitleStyle.HIGHLIGHT, 0, 16, {"hook_title": "x"})], T1)
    p.record_render({"promo-1": "out/promo-1.mp4"}, T1)
    with pytest.raises(InvalidStateTransition):
        p.edit_subtitle_style("promo-1", SubtitleStyle.FULL_SUBTITLE, T1)
    assert p.status == ProjectStatus.DONE
