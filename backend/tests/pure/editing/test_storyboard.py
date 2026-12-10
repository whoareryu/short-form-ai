import pytest
from pydantic import ValidationError

from apps.editing.app.dtos.storyboard import Storyboard, validate_storyboard
from apps.editing.domain.errors import InvalidValue


def scene(photo, seconds=4, **kw):
    return {"photo": photo, "motion": "zoom_in", "caption": "", "caption_at": "bottom", "seconds": seconds, **kw}


def good(photos=(1, 2, 3), seconds=4, **kw):  # 장면 3개(사진 1,2,3), 각 4초 → 12 + 4 = 16초
    base = {"hook_title": "말차 라떼", "music": "bright", "end_card": {"title": "카페 소소", "cta": ""},
            "scenes": [scene(i, seconds) for i in photos]}
    return Storyboard.model_validate({**base, **kw})


def test_duration_adds_hook_and_end_card():
    assert good().duration() == 16


def test_valid_passes():
    validate_storyboard(good(), photo_count=3)


@pytest.mark.parametrize("photos", [(1, 2, 4), (1, 1, 2)])  # 없는 사진, 안 쓴 사진
def test_photo_rules(photos):
    with pytest.raises(InvalidValue):
        validate_storyboard(good(photos), photo_count=3)


@pytest.mark.parametrize("photos,seconds", [((1, 2, 3), 2), ((1, 2, 3, 1, 2, 3, 1, 2), 5)])  # 10초, 44초
def test_total_must_be_15_to_30(photos, seconds):
    with pytest.raises(InvalidValue):
        validate_storyboard(good(photos, seconds), photo_count=3)


def test_extra_key_rejected():
    sb = good().model_dump()
    sb["scenes"][0]["x"] = 1
    with pytest.raises(ValidationError):
        Storyboard.model_validate(sb)


@pytest.mark.parametrize("kw", [
    {"hook_title": ""}, {"hook_title": "가" * 41}, {"music": "loud"},
    {"end_card": {"title": "", "cta": ""}}, {"end_card": {"title": "가" * 21, "cta": ""}},
    {"end_card": {"title": "카페", "cta": "가" * 26}},
    {"scenes": [scene(1), scene(2)]},  # 3개 미만
    {"scenes": [scene(i % 3 + 1) for i in range(9)]},  # 8개 초과
])
def test_field_limits(kw):
    with pytest.raises(ValidationError):
        good(**kw)


@pytest.mark.parametrize("kw", [{"seconds": 1.9}, {"seconds": 8.1}, {"motion": "spin"},
                                {"caption": "가" * 61}, {"caption_at": "middle"}, {"photo": 0}])
def test_scene_limits(kw):
    with pytest.raises(ValidationError):
        good(scenes=[{**scene(1), **kw}, scene(2), scene(3)])


def test_caption_up_to_60_chars_and_scene_up_to_8_seconds():
    ok = good().model_dump()
    ok["scenes"][0].update(caption="가" * 60, seconds=8)
    Storyboard.model_validate(ok)
    for key, value in [("caption", "가" * 61), ("seconds", 8.1)]:
        bad = good().model_dump()
        bad["scenes"][0][key] = value
        with pytest.raises(ValidationError):
            Storyboard.model_validate(bad)


def test_end_card_seconds_defaults_and_counts_in_duration():
    assert good().end_card.seconds == 2.5
    sb = good(seconds=4, end_card={"title": "카페 소소", "cta": "", "seconds": 4.0})
    assert sb.duration() == 17.5  # 장면 12 + 훅 1.5 + 끝 카드 4.0
    for seconds in (2.4, 5.1):
        with pytest.raises(ValidationError):
            good(end_card={"title": "카페 소소", "cta": "", "seconds": seconds})


def test_old_storyboard_without_end_card_seconds_is_valid():
    old = {"hook_title": "말차 라떼", "music": "calm", "end_card": {"title": "카페 소소", "cta": "지금 방문"},
           "scenes": [scene(i, 4, caption="가" * 30) for i in (1, 2, 3)]}
    sb = Storyboard.model_validate(old)
    validate_storyboard(sb, photo_count=3)
    assert sb.duration() == 16
