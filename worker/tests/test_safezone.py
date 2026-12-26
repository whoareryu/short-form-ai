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


@pytest.mark.parametrize("text", [LONG, LONG + " " + LONG, "상품 사진과 한두 줄 설명만 주세요"])
def test_caption_cues_keep_full_size_one_line_pieces(tmp_path, text):
    """긴 문장은 글자를 줄이지 않고 한 줄 조각으로 나눈다: 조각마다 58px 한 줄, 자막 띠 안, 시간은 빈틈없이 이어진다."""
    from render.reelstyle import CAPTION_SIZE, caption_clean, caption_cues, caption_fit

    cues = caption_cues(text, 2.0, 8.0)
    assert len(cues) >= 2 or caption_fit(caption_clean(text))[0].size == CAPTION_SIZE
    assert cues[0].start == pytest.approx(2.0) and cues[-1].end == pytest.approx(8.0)
    assert all(a.end == pytest.approx(b.start) for a, b in zip(cues, cues[1:]))
    assert "".join(c.text for c in cues).replace(" ", "").replace("\n", "") == text.replace(" ", "")
    for k, cue in enumerate(cues):
        f, lines = caption_fit(caption_clean(cue.text))
        assert f.size == CAPTION_SIZE and len(lines) == 1
        assert sz.problems(_box(caption_png(cue.text, [], tmp_path / f"c{k}.png")), caption=True) == []


@pytest.mark.parametrize("text, pieces", [
    # 보조 용언 앞("수 / 있어서"), 2026-12-27 실제로 어색했던 예
    ("주머니는 한 손으로 열고 닫을 수 있어서 편해요", ["주머니는 한 손으로 열고", "닫을 수 있어서 편해요"]),
    # 의존명사 앞("할 / 수")
    ("처음 써 본 사람도 쉽게 할 수 있어요", ["처음 써 본 사람도 쉽게", "할 수 있어요"]),
    # 의존명사+보조 용언이 이어진 자리("쓸 수 / 있는")
    ("사진 한 장만 올리면 바로 쓸 수 있는 영상이 나와요", ["사진 한 장만 올리면 바로", "쓸 수 있는 영상이 나와요"]),
    # 지시어가 조각 끝에 홀로 남지 않는다("건 / 이 소재")는 그대로 둔다
    ("이 니트가 보풀이 덜 일어나는 건 이 소재 덕분이에요", ["이 니트가 보풀이 덜 일어나는 건", "이 소재 덕분이에요"]),
    # 쉼표 뒤는 어디서든 나눠도 된다("하지만"이 보조 용언 글자로 시작해도 앞 낱말을 끌어오지 않는다)
    ("좋아요, 하지만 오늘은 다른 이야기를 해 볼게요", ["좋아요, 하지만 오늘은 다른", "이야기를 해 볼게요"]),
])
def test_caption_cues_do_not_break_before_dependent_noun_or_auxiliary(text, pieces):
    """조각 경계도 줄바꿈 규칙(의존명사·보조 용언 앞, 지시어 뒤 금지)을 따른다. 조각은 여전히 58px 한 줄."""
    from render.reelstyle import caption_cues, caption_one_line

    cues = caption_cues(text, 0.0, 5.0)
    assert [c.text for c in cues] == pieces
    assert all(caption_one_line(c.text) for c in cues)


def test_chunk_sentence_without_breaks_keeps_greedy_split():
    """breaks를 넘기지 않는 호출(숏폼 plan)은 예전처럼 폭이 차는 곳에서 나눈다."""
    from plan.subtitles import chunk_sentence
    from render.reelstyle import CAPTION_CHARS, awkward_break, caption_one_line

    text = "주머니는 한 손으로 열고 닫을 수 있어서 편해요"
    kw = dict(max_chars=CAPTION_CHARS, max_lines=1, fits=caption_one_line)
    assert [c.text for c in chunk_sentence(text, 0, 5, None, **kw)] == ["주머니는 한 손으로 열고 닫을 수", "있어서 편해요"]
    assert awkward_break("수", "있어서") and awkward_break("이", "순서") and not awkward_break("좋아요,", "하지만")


def test_promo_captions_are_one_line_pieces_with_or_without_voice(tmp_path):
    from render.promo import promo_overlays

    board = {"hook_title": "퇴근길 한 잔", "end_card": {"title": "노을머뭄", "cta": "오늘 들러 보세요", "seconds": 2.5},
             "scenes": [{"photo": 1, "motion": "static", "caption": LONG, "caption_at": "bottom", "seconds": 5.0},
                        {"photo": 1, "motion": "static", "caption": LONG, "caption_at": "top", "seconds": 5.0}]}
    for voice in (None, lambda text: len(text) / 5.8):
        overlays = promo_overlays(board, tmp_path, voice)
        captions = [png for png, _, _ in overlays if png.name.startswith("caption-")]
        assert len(captions) >= 4
        for png in captions:  # 0번 장면은 아래(자막 띠), 1번 장면은 위
            assert sz.problems(_box(png), caption=png.name.startswith("caption-0")) == []
