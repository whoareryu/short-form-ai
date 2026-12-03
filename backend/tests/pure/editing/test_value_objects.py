"""값 객체 검증 테스트."""

import dataclasses

import pytest

from apps.editing.domain.errors import InvalidArtifactName, InvalidValue
from apps.editing.domain.value_objects.artifact_name import validate_artifact_name
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import SubtitleStyle
from apps.editing.domain.value_objects.transcript import TranscriptSegment


@pytest.mark.parametrize("name", ["a", "thumb.jpg", "persons/p1.jpg", "out/short_0-final.mp4", "a" * 200])
def test_valid_artifact_names(name):
    assert validate_artifact_name(name) == name


@pytest.mark.parametrize(
    "name",
    ["", "/abs.jpg", "../x", "a/../b", "a..b", "a/", "a//b", ".hidden", "-x", "a b", "a\\b",
     "a\n", "한글.jpg", "a" * 201, "a/.b"],
)
def test_invalid_artifact_names(name):
    with pytest.raises(InvalidArtifactName):
        validate_artifact_name(name)


def test_person_requires_ids():
    assert Person("p1", "persons/p1.jpg").person_id == "p1"
    with pytest.raises(InvalidValue):
        Person("", "persons/p1.jpg")


def test_person_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        Person("p1", "t.jpg").person_id = "p2"  # type: ignore[misc]


@pytest.mark.parametrize("start,end", [(-1, 1), (2, 2), (3, 1), (float("nan"), 1), (0, float("inf"))])
def test_segment_time_range(start, end):
    with pytest.raises(InvalidValue):
        TranscriptSegment("s1", start, end, "hi")


def test_segment_valid():
    seg = TranscriptSegment("s1", 0, 1.5, "")
    assert (seg.start, seg.end, seg.text) == (0, 1.5, "")
    with pytest.raises(InvalidValue):
        TranscriptSegment("", 0, 1, "x")


def _short(**kw):
    base = dict(short_id="sh1", index=0, title="t", style=SubtitleStyle.HIGHLIGHT, start=0, end=10, edl={"cuts": [1]})
    return Short(**{**base, **kw})


def test_short_copies_edl_and_with_output():
    edl = {"cuts": [1]}
    short = _short(edl=edl)
    edl["new"] = 1
    assert "new" not in short.edl
    named = short.with_output("out/sh1.mp4")
    assert named.output_name == "out/sh1.mp4" and short.output_name is None
    assert named.edl == short.edl


@pytest.mark.parametrize("kw", [{"start": 5, "end": 5}, {"start": -1}, {"end": float("inf")}, {"end": float("nan")}, {"index": -1}, {"short_id": ""}])
def test_short_validation(kw):
    with pytest.raises(InvalidValue):
        _short(**kw)
