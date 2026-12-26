"""인스타 릴스 자막 배치 가이드(render.safezone) 값과 릴스 글자 체계(render.reelstyle)의 배치."""

import pytest
from PIL import Image

from render import safezone as sz
from render.reelstyle import (BOTTOM_CENTER, MARGIN, RIGHT_SAFE, TAG_STEP, TAG_TOP, TOP_CENTER, caption_png, end_card_png,
                              foot_png, hook_png, tag_png)

LONG = "뚜껑을 한 손으로 열고 닫을 수 있어서 출근길에도 편하게 마셔요"


def _inside(box, outer):
    return outer[0] <= box[0] and outer[1] <= box[1] and box[2] <= outer[2] and box[3] <= outer[3]


def test_guide_values_match_the_picture():
    """그림(1080×1920 환산)에서 잰 값: 안전 영역 안에 자막 띠·눈높이·이미지 자리가 들고, 비우기와 안전 영역이 맞닿는다."""
    assert (sz.W, sz.H) == (1080, 1920)
    assert sz.SAFE == (152, 210, 928, 1600)
    assert sz.CLEAR_BOTTOM == (0, sz.SAFE_BOTTOM, sz.W, sz.H)
    assert sz.CLEAR_BUTTONS[0] == sz.SAFE_RIGHT and sz.CLEAR_BUTTONS[2:] == (sz.W, sz.H)
    assert sz.CAPTION_BAND == (980, 1120) and sz.CAPTION_CENTER == 1050 and sz.CAPTION_H == 140
    for box in (sz.CAPTION_BOX, sz.EYE_BAND, sz.IMAGE_TOP, sz.IMAGE_BOTTOM):
        assert _inside(box, sz.SAFE) and not sz.problems(box)
    assert sz.EYE_BAND[3] < sz.CAPTION_BAND[0] < sz.CAPTION_BAND[1] < sz.IMAGE_BOTTOM[1]  # 위에서부터 눈높이 → 자막 → 아래 이미지
    assert sz.IMAGE_TOP[3] < sz.EYE_BAND[1]


def test_problems_names_each_rule():
    assert sz.problems((100, 300, 400, 400))[0].startswith("안전 영역 밖")
    assert "아래 비우기(채널명·설명글)와 겹침" in sz.problems((200, 1580, 400, 1640))
    assert "오른쪽 버튼 줄과 겹침" in sz.problems((800, 1000, 960, 1050))
    assert sz.problems((200, 1130, 600, 1200), caption=True) == ["자막 띠 (980, 1120) 밖"]
    assert sz.problems((300, 650, 500, 700), eyes=True) == ["눈높이 띠와 겹침"]
    assert sz.problems((300, 650, 500, 700)) == []  # 인물 영상이 아니면 눈높이 띠는 보지 않는다


def _box(path):
    with Image.open(path) as img:
        return img.getchannel("A").getbbox()


def test_reelstyle_margins_come_from_the_guide():
    assert MARGIN - 18 == sz.SAFE_LEFT and sz.W - RIGHT_SAFE == sz.SAFE_RIGHT
    assert BOTTOM_CENTER == sz.CAPTION_CENTER


@pytest.mark.parametrize("text", ["오늘도 고생한 당신", "퇴근길, 잠깐 쉬어갈래요?", LONG, LONG + " " + LONG])
def test_bottom_caption_sits_in_caption_band(tmp_path, text):
    box = _box(caption_png(text, [], tmp_path / "bottom.png", BOTTOM_CENTER))
    assert sz.problems(box, caption=True) == []


@pytest.mark.parametrize("text", ["퇴근길, 잠깐 쉬어갈래요?", LONG])
def test_hook_and_top_caption_stay_in_safe_area(tmp_path, text):
    for top in (0, 160, 460):
        assert sz.problems(_box(hook_png(text, tmp_path / "hook.png", top))) == []
    assert sz.problems(_box(caption_png(text, [], tmp_path / "top.png", TOP_CENTER))) == []


def test_tags_stay_in_safe_area_below_eye_band(tmp_path):
    for k, text in enumerate(["가상 상품 · AI 예시", "AI 음성"]):
        box = _box(tag_png(text, tmp_path / f"t{k}.png", TAG_TOP + k * TAG_STEP, left=MARGIN, size=34))
        assert sz.problems(box, eyes=True) == []


@pytest.mark.parametrize("title, sub", [("노을머뭄", "실제로 팔지 않는 가상 상품이에요"),
                                        ("한 줄로는 들어가지 않는 아주 긴 가게 이름", LONG + " " + LONG)])
def test_end_card_text_and_credit_foot_stay_in_safe_area(tmp_path, title, sub):
    foot = "음악: 아주 긴 곡 제목과 만든 사람 이름 · CC BY 4.0 · 사진 4장으로 CutPick이 만든 광고 · @cutpick.ai"
    with Image.open(end_card_png(title, sub, tmp_path / "end.png", foot)) as img:
        text = Image.eval(img.convert("L"), lambda v: 255 if v > 60 else 0)  # 잉크 바탕(바탕은 어디든 된다) 위의 글자·선만
    assert sz.problems(text.getbbox()) == []
    assert sz.problems(_box(foot_png(foot, tmp_path / "foot.png"))) == []
