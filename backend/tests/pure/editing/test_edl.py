"""EDL v0 형식 테스트."""

import pytest
from pydantic import ValidationError

from apps.editing.app.dtos.edl import Edl

SAMPLE = {
    "version": 1,
    "cuts": [{"start": 0, "end": 2}, {"start": 2, "end": 5}],
    "subtitles": [{"start": 0, "end": 1, "text": "안녕", "emphasis": True}],
    "stickers": [{"tag": "laugh", "start": 0, "end": 1, "x": 0.5, "y": 0.5, "scale": 1.2}],
    "filter": "warm",
    "blur_track_ids": ["t1"],
    "reframe": [{"t": 0, "cx": 0.5, "cy": 0.4}],
}


def test_full_sample_round_trips():
    assert Edl.model_validate(SAMPLE).model_dump() == SAMPLE


def test_minimal_edl_has_defaults():
    edl = Edl.model_validate({"version": 1, "cuts": [{"start": 0, "end": 1}]})
    assert edl.model_dump() == {"version": 1, "cuts": [{"start": 0, "end": 1}], "subtitles": [], "stickers": [],
                                "filter": None, "blur_track_ids": [], "reframe": []}
    sub = Edl.model_validate({**SAMPLE, "subtitles": [{"start": 0, "end": 1, "text": ""}],
                              "stickers": [{"tag": "a", "start": 0, "end": 1, "x": 0, "y": 1}]})
    assert sub.subtitles[0].emphasis is False and sub.stickers[0].scale == 1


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
        _with(blur_track_ids=["t" * 101]),
        _with(blur_track_ids=["t"] * 1001),
        _with(reframe=[{"t": -1, "cx": 0.5, "cy": 0.5}]),
        _with(reframe=[{"t": 0, "cx": 1.5, "cy": 0.5}]),
        _with(reframe=[{"t": 0, "cx": 0.5, "cy": 0.5}] * 5001),
    ],
)
def test_invalid_edl(data):
    with pytest.raises(ValidationError):
        Edl.model_validate(data)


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
