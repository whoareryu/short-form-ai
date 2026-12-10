"""음성 길이에 맞춰 장면 길이를 늘리는 fit_storyboard 테스트. 가짜 길이 함수를 쓴다."""

import copy

from tts.fit import end_card_line, fit_storyboard


def fake(text):
    return len(text) / 4.5


def sb(seconds=3, caption="가" * 18, end=None):
    return {
        "hook_title": "훅",
        "scenes": [{"photo": 1, "motion": "static", "caption": caption, "caption_at": "bottom", "seconds": seconds}],
        "end_card": end or {"title": "컷픽", "cta": "지금 확인해 보세요"},
        "music": "calm",
    }


def test_fit_extends_short_scene():
    assert fit_storyboard(sb(3), fake)["scenes"][0]["seconds"] == 4.6  # 4.0 + 0.6
    assert fit_storyboard(sb(6), fake)["scenes"][0]["seconds"] == 6


def test_fit_skips_empty_caption():
    def boom(text):
        assert text.strip() and "컷픽" in text, "빈 문구에는 부르지 않는다"
        return 1.0

    assert fit_storyboard(sb(3, caption="  "), boom)["scenes"][0]["seconds"] == 3


def test_fit_end_card():
    assert end_card_line({"title": "컷픽", "cta": "지금 확인해 보세요"}) == "컷픽, 지금 확인해 보세요"
    assert end_card_line({"title": "컷픽", "cta": ""}) == "컷픽"
    out = fit_storyboard(sb(), lambda t: 4.0)
    assert out["end_card"]["seconds"] == 4.5
    assert fit_storyboard(sb(), lambda t: 1.0)["end_card"]["seconds"] == 2.5
    assert fit_storyboard(sb(end={"title": "컷픽", "cta": ""}), fake)["end_card"]["seconds"] == 2.5


def test_fit_old_storyboard_gets_end_seconds():
    old = sb()
    before = copy.deepcopy(old)
    out = fit_storyboard(old, fake)
    assert out["end_card"]["seconds"] >= 2.5
    assert old == before
    assert "seconds" not in old["end_card"]
