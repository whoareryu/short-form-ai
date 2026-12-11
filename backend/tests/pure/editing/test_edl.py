"""EDL v0 형식 테스트."""

import pytest
from pydantic import ValidationError

from apps.editing.app.dtos.edl import Edl

SAMPLE = {
    "version": 1,
    "cuts": [{"start": 0, "end": 2}, {"start": 2, "end": 5}],
    "subtitles": [{"start": 0, "end": 1, "text": "안녕", "emphasis": True, "emphasis_words": ["안녕"],
                   "word_times": [[0.1, 0.9]]}],
    "stickers": [{"tag": "laugh", "start": 0, "end": 1, "x": 0.5, "y": 0.5, "scale": 1.2}],
    "filter": "warm",
    "blur_track_ids": ["t1"],
    "reframe": [{"t": 0, "cx": 0.5, "cy": 0.4}],
    "hook_title": "이 장면이 시작이다",
    "end_card": "전체 영상이 궁금하다면",
}


def test_full_sample_round_trips():
    assert Edl.model_validate(SAMPLE).model_dump() == SAMPLE


def test_edl_accepts_hook_title_end_card_emphasis_words():
    edl = Edl.model_validate(SAMPLE)
    assert edl.hook_title == "이 장면이 시작이다" and edl.end_card == "전체 영상이 궁금하다면"
    assert edl.subtitles[0].emphasis_words == ["안녕"]
    assert Edl.model_validate(_with(hook_title="가" * 40, end_card="가" * 100)).hook_title == "가" * 40


def test_edl_rejects_hook_title_over_40():
    with pytest.raises(ValidationError):
        Edl.model_validate(_with(hook_title="가" * 41))


def test_edl_rejects_emphasis_words_over_10():
    with pytest.raises(ValidationError):
        Edl.model_validate(_with(subtitles=[{"start": 0, "end": 1, "text": "a", "emphasis_words": ["w"] * 11}]))


def test_minimal_edl_has_defaults():
    edl = Edl.model_validate({"version": 1, "cuts": [{"start": 0, "end": 1}]})
    assert edl.model_dump() == {"version": 1, "cuts": [{"start": 0, "end": 1}], "subtitles": [], "stickers": [],
                                "filter": None, "blur_track_ids": [], "reframe": [],
                                "hook_title": None, "end_card": None}
    sub = Edl.model_validate({**SAMPLE, "subtitles": [{"start": 0, "end": 1, "text": ""}],
                              "stickers": [{"tag": "a", "start": 0, "end": 1, "x": 0, "y": 1}]})
    assert sub.subtitles[0].emphasis is False and sub.subtitles[0].emphasis_words == [] and sub.stickers[0].scale == 1
    assert sub.subtitles[0].word_times is None  # 낱말 시각이 없는 옛 EDL도 받는다


def test_word_times_match_words_in_order_inside_cue():
    cue = {"start": 1, "end": 3, "text": "그래서 제가\n사표를"}
    ok = Edl.model_validate(_with(subtitles=[{**cue, "word_times": [[1, 1.5], [1.5, 1.5], [2, 3]]}]))
    assert ok.subtitles[0].word_times == [[1, 1.5], [1.5, 1.5], [2, 3]]
    assert Edl.model_validate(_with(subtitles=[{**cue, "word_times": None}])).subtitles[0].word_times is None
    for bad in (
        [[1, 1.5], [2, 3]],  # 낱말 수(3)와 다름
        [[1, 1.5], [2, 3], [2.5, 3], [2.8, 3]],
        [[0.5, 1.5], [1.5, 2], [2, 3]],  # 자막 시작 전
        [[1, 1.5], [1.5, 2], [2, 3.5]],  # 자막 끝 뒤
        [[1, 1.5], [2, 2.5], [1.8, 3]],  # 역순
        [[1, 1.5], [2, 1.8], [2, 3]],  # start > end
        [[1, 1.5], [1.5, 2], [2]],  # 쌍이 아님
        [[1, 1.5], [1.5, 2], ["2", 3]],  # 문자열
    ):
        with pytest.raises(ValidationError):
            Edl.model_validate(_with(subtitles=[{**cue, "word_times": bad}]))
    with pytest.raises(ValidationError):  # 250개 상한
        Edl.model_validate(_with(cuts=[{"start": 0, "end": 300}], subtitles=[
            {"start": 0, "end": 300, "text": "a " * 251, "word_times": [[0, 1]] * 251}]))


def _with(**kw):
    return {**SAMPLE, **kw}


@pytest.mark.parametrize(
    "data",
    [
        _with(version=2),
        _with(cuts=[]),
        {k: v for k, v in SAMPLE.items() if k != "cuts"},
        _with(extra=1),
        _with(cuts=[{"start": 2, "end": 2}]),
        _with(cuts=[{"start": -1, "end": 2}]),
        _with(cuts=[{"start": 0, "end": 3}, {"start": 2, "end": 5}]),  # 겹침
        _with(cuts=[{"start": 3, "end": 5}, {"start": 0, "end": 2}]),  # 순서
        _with(cuts=[{"start": 0, "end": float("nan")}]),
        _with(cuts=[{"start": 0, "end": 1, "x": 1}]),
        _with(subtitles=[{"start": 0, "end": 1, "text": "a" * 501}]),
        _with(subtitles=[{"start": 0, "end": 1, "text": "a\x00"}]),
        _with(subtitles=[{"start": 1, "end": 0, "text": "a"}]),
        _with(subtitles=[{"start": 0, "end": 1, "text": "a"}] * 2001),
        _with(stickers=[{"tag": "a", "start": 0, "end": 1, "x": 1.1, "y": 0}]),
        _with(stickers=[{"tag": "a", "start": 0, "end": 1, "x": 0, "y": -0.1}]),
        _with(stickers=[{"tag": "a", "start": 0, "end": 1, "x": 0, "y": 0, "scale": 0.01}]),
        _with(stickers=[{"tag": "a", "start": 0, "end": 1, "x": 0, "y": 0, "scale": 3.1}]),
        _with(stickers=[{"tag": "t" * 51, "start": 0, "end": 1, "x": 0, "y": 0}]),
        _with(stickers=[{"tag": "", "start": 0, "end": 1, "x": 0, "y": 0}]),
        _with(stickers=[{"tag": "a", "start": 0, "end": 1, "x": 0, "y": 0}] * 201),
        _with(filter="f" * 51),
        _with(hook_title="가" * 41),
        _with(end_card="가" * 101),
        _with(subtitles=[{"start": 0, "end": 1, "text": "a", "emphasis_words": ["w"] * 11}]),
        _with(subtitles=[{"start": 0, "end": 1, "text": "a", "emphasis_words": ["w" * 51]}]),
        _with(blur_track_ids=["t" * 101]),
        _with(blur_track_ids=["t"] * 1001),
        _with(reframe=[{"t": -1, "cx": 0.5, "cy": 0.5}]),
        _with(reframe=[{"t": 0, "cx": 1.5, "cy": 0.5}]),
        _with(reframe=[{"t": 0, "cx": 0.5, "cy": 0.5}] * 5001),
        _with(subtitles=[{"start": 4, "end": 5.5, "text": "a"}]),  # 출력 길이(5초)를 넘음
        _with(subtitles=[{"start": 6, "end": 7, "text": "a"}]),
        _with(reframe=[{"t": 5.5, "cx": 0.5, "cy": 0.5}]),
        _with(stickers=[{"tag": "a", "start": 4, "end": 5.5, "x": 0, "y": 0}]),  # 스티커도 출력 길이 안
    ],
)
def test_invalid_edl(data):
    with pytest.raises(ValidationError):
        Edl.model_validate(data)


def test_output_times_may_reach_output_duration():
    """출력 길이는 cut 길이의 합(SAMPLE은 2 + 3 = 5초)이고, 끝 시각이 그와 같아도 된다."""
    edl = Edl.model_validate(_with(subtitles=[{"start": 4, "end": 5, "text": "a"}],
                                   reframe=[{"t": 5, "cx": 0.5, "cy": 0.5}]))
    assert edl.subtitles[0].end == 5 and edl.reframe[0].t == 5
    # 0.3 - 0.1 = 0.19999999999999998 같은 부동소수 오차로 거부하지 않는다
    Edl.model_validate({"version": 1, "cuts": [{"start": 0.1, "end": 0.3}],
                        "subtitles": [{"start": 0, "end": 0.2, "text": "a"}]})


@pytest.mark.parametrize("patch", [
    {"version": True},
    {"cuts": [{"start": "0", "end": 2}]},
    {"cuts": [{"start": False, "end": 2}]},
    {"subtitles": [{"start": 0, "end": 1, "text": "x", "emphasis": "yes"}]},
    {"subtitles": [{"start": 0, "end": 1, "text": "x", "emphasis": 1}]},
])
def test_type_coercion_rejected_like_json_schema(patch):
    """JSON Schema가 거부하는 문자열 숫자·불리언 숫자를 pydantic도 거부한다."""
    with pytest.raises(ValidationError):
        Edl.model_validate({**SAMPLE, **patch})


def test_int_seconds_accepted_in_strict_mode():
    assert Edl.model_validate({"version": 1, "cuts": [{"start": 0, "end": 1}]}).cuts[0].end == 1


def test_job_result_seconds_are_strict():
    from apps.editing.app.dtos.job_results import AnalyzeResult

    with pytest.raises(ValidationError):
        AnalyzeResult.model_validate({"transcript": [{"segment_id": "s1", "start": "0", "end": 1, "text": "x"}]})
