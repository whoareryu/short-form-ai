"""릴스 문장 기계 검사(studio.wording): 훅 되풀이, 이어지는 장면의 같은 사진."""

import pytest

from studio.wording import repeat_problems, storyboard_problems


@pytest.mark.parametrize("hook, first", [
    ("자막 모양을 바꿀 수 있어요", "다 만든 숏폼도 자막 모양을 바꿔요"),
    ("두 명으로 잡힌 사람 합칠 수 있어요", "한 사람이 둘로 떠도 직접 합치면 돼요"),  # 합칠·합치면은 같은 말
    ("가죽 지갑이 얇아졌어요", "카드 다섯 장 넣어도 지갑이 얇아요"),  # 새 낱말이 있어도 서술어까지 같다
])
def test_first_line_repeating_hook_is_a_problem(hook, first):
    assert repeat_problems(hook, first, "첫 자막")


@pytest.mark.parametrize("hook, first", [
    ("라테에서 군밤이 씹혀요", "달기만 한 라테, 아쉬웠어요?"),
    ("말 없는 영상도 이제 잘라 줘요", "소리만 있는 구간을 골라 내요"),
    ("사진 네 장이 광고가 됐어요", "설명 몇 줄만 적으면 돼요"),
    ("자막 색을 바꿀 수 있어요", "자막 색은 결과 화면에서 골라요"),  # 조사(을·은)를 떼고 본다
    ("숏폼 평가를 남길 수 있어요", "별점 하나로 숏폼 평가가 끝나요"),  # 같은 낱말이 있어도 서술어가 다르다
    ("밤 라테에 군밤이 들어가요", "군밤을 껍질째 구워 라테에 넣어요"),
])
def test_first_line_with_new_information_is_fine(hook, first):
    assert repeat_problems(hook, first, "첫 자막") == []


def board(photos, hook="라테에서 군밤이 씹혀요", first="밤을 껍질째 구워요"):
    scenes = [{"photo": p, "motion": "static", "caption": "다음 장면이에요", "caption_at": "bottom", "seconds": 3}
              for p in photos]
    scenes[0]["caption"] = first
    return {"hook_title": hook, "scenes": scenes, "end_card": {"title": "가게", "cta": "c", "seconds": 2.5}}


def test_same_photo_in_a_row_is_a_problem():
    assert any("같은 사진" in p for p in storyboard_problems(board([1, 1, 2])))
    assert storyboard_problems(board([1, 2, 1])) == []


def test_storyboard_first_caption_repeating_hook_is_a_problem():
    assert any("되풀이" in p for p in storyboard_problems(board([1, 2], "자막 모양을 바꿀 수 있어요",
                                                               "자막 모양을 바로 바꿔요")))
