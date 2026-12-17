"""음성 길이에 맞춰 훅·장면·끝 카드 길이를 정하는 fit_storyboard 테스트. 가짜 길이 함수를 쓴다."""

import copy

from tts.fit import SCENE_PAD, end_card_line, fit_storyboard


def fake(text):
    return len(text) / 4.5


def sb(seconds=3, caption="가" * 18, end=None):
    return {
        "hook_title": "훅",
        "scenes": [{"photo": 1, "motion": "static", "caption": caption, "caption_at": "bottom", "seconds": seconds}],
        "end_card": end or {"title": "컷픽", "cta": "지금 확인해 보세요"},
        "music": "calm",
    }


def test_fit_matches_voice_both_ways():
    assert fit_storyboard(sb(3), fake)["scenes"][0]["seconds"] == 4.2  # 4.0 + 0.2
    assert fit_storyboard(sb(6), fake)["scenes"][0]["seconds"] == 4.2  # Claude가 쓴 6초는 줄인다


def test_fit_gap_within_pad_plus_rounding():
    for n in range(1, 40):
        caption = "가" * n
        voice = fake(caption)
        seconds = fit_storyboard(sb(8, caption=caption), fake)["scenes"][0]["seconds"]
        assert seconds == 1.5 or voice + SCENE_PAD <= seconds <= voice + SCENE_PAD + 0.1 + 1e-9


def test_fit_short_and_empty_caption_use_floor():
    assert fit_storyboard(sb(3, caption="가"), fake)["scenes"][0]["seconds"] == 1.5

    def boom(text):
        assert text.strip(), "빈 문구에는 부르지 않는다"
        return 1.0

    assert fit_storyboard(sb(3, caption="  "), boom)["scenes"][0]["seconds"] == 1.5


def test_fit_hook_seconds_from_voice():
    board = sb()
    board["hook_title"] = "가" * 9  # 2.0초 + 0.2
    assert fit_storyboard(board, fake)["hook_seconds"] == 2.2
    board["hook_title"] = "가"  # 0.22초 + 0.2 → 하한 1.2
    assert fit_storyboard(board, fake)["hook_seconds"] == 1.2


def test_fit_end_card():
    assert end_card_line({"title": "컷픽", "cta": "지금 확인해 보세요"}) == "컷픽. 지금 확인해 보세요."
    assert end_card_line({"title": "새물곰 텀블러예요", "cta": "실제로 팔지 않는 가상 상품이에요"}) == (
        "새물곰 텀블러예요. 실제로 팔지 않는 가상 상품이에요.")  # 두 문장, 문구 글자는 그대로
    assert end_card_line({"title": "궁금하죠?", "cta": "검색해 보세요!"}) == "궁금하죠? 검색해 보세요!"
    assert end_card_line({"title": "  ", "cta": "검색해 보세요"}) == "검색해 보세요."  # 공백 제목은 문구만
    assert end_card_line({"title": "컷픽", "cta": ""}) == "컷픽"
    out = fit_storyboard(sb(), lambda t: 4.0)
    assert out["end_card"]["seconds"] == 4.5
    assert fit_storyboard(sb(), lambda t: 1.0)["end_card"]["seconds"] == 2.5
    assert fit_storyboard(sb(end={"title": "컷픽", "cta": ""}), fake)["end_card"]["seconds"] == 2.5
    long_card = {"title": "컷픽", "cta": "", "seconds": 5.0}
    assert fit_storyboard(sb(end=long_card), fake)["end_card"]["seconds"] == 2.5  # 음성보다 길면 줄인다


def test_fit_extend_only_keeps_contract_shape():
    # compose가 지금 계약(장면 2초 이상, hook_seconds 없음)에 맞춰 쓰는 늘리기만 하는 규칙
    assert fit_storyboard(sb(3), fake, extend_only=True)["scenes"][0]["seconds"] == 4.2
    assert fit_storyboard(sb(6), fake, extend_only=True)["scenes"][0]["seconds"] == 6
    assert fit_storyboard(sb(3, caption="  "), fake, extend_only=True)["scenes"][0]["seconds"] == 3
    long_card = {"title": "컷픽", "cta": "", "seconds": 5.0}
    out = fit_storyboard(sb(end=long_card), fake, extend_only=True)
    assert out["end_card"]["seconds"] == 5.0
    assert "hook_seconds" not in out


def test_fit_old_storyboard_gets_end_seconds():
    old = sb()
    before = copy.deepcopy(old)
    out = fit_storyboard(old, fake)
    assert out["end_card"]["seconds"] >= 2.5
    assert old == before
    assert "seconds" not in old["end_card"] and "hook_seconds" not in old
