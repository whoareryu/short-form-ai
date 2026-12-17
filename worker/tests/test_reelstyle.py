"""릴스 화면 요소(render.reelstyle)의 인스타 안전 영역과 두 줄 나누기."""

import pytest
from PIL import Image

from render.overlays import H, W
from render.reelstyle import (BOTTOM_CENTER, MARGIN, RIGHT_SAFE, TAG_STEP, TAG_TOP, TAPE_PAD, TOP_CENTER, balance,
                              caption_png, end_card_png, fit, font, foot_png, hook_png, sentence_end, tag_png)

TOP_UI = 220  # 인스타 위 UI가 가리는 높이
BOTTOM_UI = H - 380  # 인스타 아래 UI가 가리기 시작하는 곳
LONG = "뚜껑을 한 손으로 열고 닫을 수 있어서 출근길에도 편하게 마셔요"


def _box(path):
    with Image.open(path) as img:
        return img.getchannel("A").getbbox()


@pytest.mark.parametrize("text", ["퇴근길, 잠깐 쉬어갈래요?", LONG])
def test_hook_and_top_caption_stay_below_top_ui(tmp_path, text):
    for top in (0, 160):
        box = _box(hook_png(text, tmp_path / "hook.png", top))
        assert box[1] >= TOP_UI and box[2] <= W - RIGHT_SAFE
    box = _box(caption_png(text, [], tmp_path / "top.png", TOP_CENTER))
    assert box[1] >= TOP_UI and box[2] <= W - RIGHT_SAFE


@pytest.mark.parametrize("text", ["오늘도 고생한 당신", LONG])
def test_bottom_caption_stays_above_bottom_ui(tmp_path, text):
    box = _box(caption_png(text, [], tmp_path / "bottom.png", BOTTOM_CENTER))
    assert box[3] <= BOTTOM_UI and box[2] <= W - RIGHT_SAFE


def test_tags_sit_in_left_column_below_top_ui(tmp_path):
    first = _box(tag_png("가상 상품 · AI 예시", tmp_path / "a.png", left=MARGIN))
    second = _box(tag_png("AI 음성", tmp_path / "b.png", TAG_TOP + TAG_STEP, left=MARGIN))
    assert first[:2] == (MARGIN, TAG_TOP) and second[:2] == (MARGIN, TAG_TOP + TAG_STEP)
    assert first[3] < second[1]  # 두 꼬리표가 겹치지 않는다
    assert max(first[2], second[2]) <= W - RIGHT_SAFE


@pytest.mark.parametrize("title, sub", [("노을머뭄", "실제로 팔지 않는 가상 상품이에요"),
                                        ("한 줄로는 들어가지 않는 아주 긴 가게 이름", LONG + " " + LONG)])
def test_end_card_text_stays_left_of_right_safe(tmp_path, title, sub):
    with Image.open(end_card_png(title, sub, tmp_path / "end.png")) as img:
        text = Image.eval(img.convert("L"), lambda v: 255 if v > 100 else 0)  # 잉크 바탕(어두움) 위의 밝은 글자·선만
    box = text.getbbox()
    assert box[2] <= W - RIGHT_SAFE and box[3] <= BOTTOM_UI
    assert _box(foot_png("사진 4장으로 CutPick이 만든 광고 · @cutpick.devlog", tmp_path / "foot.png"))[2] <= W - RIGHT_SAFE




# 예전 규칙(두 줄 길이만 맞춤)은 아래 폭에서 모두 의존명사·보조 용언 앞에서 끊거나 쉼표를 건너뛰었다
@pytest.mark.parametrize("text, ratio, want", [
    ("가볍게 들 수 있는 컵", 0.7, ["가볍게", "들 수 있는 컵"]),  # 예전: 가볍게 들 / 수 있는 컵
    ("아침에 마실 때 좋아요", 0.75, ["아침에", "마실 때 좋아요"]),  # 예전: 아침에 마실 / 때 좋아요
    ("열고 닫을 수 있어서 편해요", 0.9, ["열고 닫을 수 있어서", "편해요"]),  # 예전: 열고 닫을 수 / 있어서 편해요
    ("오늘도 고생한 당신, 라떼 어때요?", 0.7, ["오늘도 고생한 당신,", "라떼 어때요?"]),  # 예전: 오늘도 고생한 / 당신, ...
])
def test_balance_avoids_dependent_nouns_and_prefers_comma(text, ratio, want):
    f = font("text", 58)
    assert balance(["", ""], text, f, round(f.getlength(text) * ratio)) == want


def test_caption_never_starts_line_with_dependent_noun():
    for text in ("뚜껑을 한 손으로 열고 닫을 수 있어서 편해요", "가볍게 들 수 있는 컵이라 매일 들고 다녀요"):
        _, lines = fit(text, "text", W - MARGIN - RIGHT_SAFE - 2 * TAPE_PAD[0], 2, 58, 42)
        assert all(line.split()[0] not in ("수", "때", "것", "있어서", "있는") for line in lines)


def test_balance_still_evens_plain_lines():
    text = "부드럽게 스며드는 한 잔의 여유"
    f = font("text", 58)
    lines = balance(["", ""], text, f, round(f.getlength(text) * 0.7))
    widths = [f.getlength(line) for line in lines]
    assert max(widths) - min(widths) < f.getlength(text) / 2


def test_balance_does_not_leave_demonstrative_at_line_end():
    text = "니트 늙는 건 이 순서 때문이에요"  # 예전: 니트 늙는 건 이 / 순서 때문이에요
    f = font("display", 80)
    lines = balance(["", ""], text, f, round(f.getlength(text) * 0.6))
    assert lines[0].split()[-1] not in ("이", "그", "저")
    assert " ".join(lines) == text


@pytest.mark.parametrize("text, want", [("밤을 껍질째 구워요.", "밤을 껍질째 구워요"), ("아쉬웠어요?", "아쉬웠어요?"),
                                        ("그런데...", "그런데..."), ("씹혀요", "씹혀요"), ("다 됐어요. ", "다 됐어요")])
def test_sentence_end_drops_single_final_period(text, want):
    assert sentence_end(text) == want


def test_caption_and_hook_draw_without_final_period(tmp_path):
    def ink(png):
        with Image.open(png) as img:
            return img.getchannel("A").getbbox()

    assert ink(caption_png("밤을 구워요.", [], tmp_path / "a.png")) == ink(caption_png("밤을 구워요", [], tmp_path / "b.png"))
    assert ink(hook_png("밤을 구워요.", tmp_path / "c.png")) == ink(hook_png("밤을 구워요", tmp_path / "d.png"))
