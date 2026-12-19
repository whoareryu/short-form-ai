"""배경음악 목록 테스트. 임시 폴더에 빈 파일을 만들어 확인한다."""

import re
from pathlib import Path

import pytest

from render import music
from render.music import credit_for, track_for

ALL = [t for tracks in music._TRACKS.values() for t in tracks]
LICENSES = Path(music.__file__).resolve().parent.parent / "assets" / "music" / "LICENSES.txt"
FETCH = Path(music.__file__).resolve().parent.parent / "scripts" / "fetch_music.sh"


def _touch_all(folder):
    for t in ALL:
        (folder / t.name).touch()


def test_key가_없으면_분위기의_첫_곡(tmp_path):
    _touch_all(tmp_path)
    assert track_for("calm", tmp_path) == (tmp_path / "projector-screen.mp3", 6.0)
    assert track_for("bright", tmp_path) == (tmp_path / "doodles.mp3", 0.0)
    assert track_for("upbeat", tmp_path) == (tmp_path / "pop-city.mp3", 0.0)


def test_파일이_없으면_None(tmp_path):
    assert track_for("calm", tmp_path) is None
    assert track_for("calm", tmp_path, key="p1") is None


def test_모르는_분위기는_ValueError(tmp_path):
    with pytest.raises(ValueError):
        track_for("sad", tmp_path)


def test_새_프로젝트는_같은_곡이_연달아_나오지_않고_목록을_한_바퀴_돈다(tmp_path):
    _touch_all(tmp_path)
    pool = [t.name for t in music._TRACKS["calm"]]
    picks = [track_for("calm", tmp_path, key=f"p{i}")[0].name for i in range(2 * len(pool))]
    assert picks[:len(pool)] == pool and picks[len(pool):] == pool
    assert all(a != b for a, b in zip(picks, picks[1:]))


def test_같은_프로젝트는_다시_렌더해도_같은_곡(tmp_path):
    _touch_all(tmp_path)
    first = track_for("upbeat", tmp_path, key="p1")
    track_for("upbeat", tmp_path, key="p2")
    assert track_for("upbeat", tmp_path, key="p1") == first


def test_분위기마다_따로_돌지만_다른_분위기_기록은_건드리지_않는다(tmp_path):
    _touch_all(tmp_path)
    assert track_for("bright", tmp_path, key="a")[0].name == "doodles.mp3"
    assert track_for("calm", tmp_path, key="b")[0].name == "projector-screen.mp3"
    assert track_for("bright", tmp_path, key="c")[0].name == music._TRACKS["bright"][1].name


def test_파일이_있는_곡만_돌린다(tmp_path):
    (tmp_path / "doodles.mp3").touch()
    assert track_for("bright", tmp_path, key="p1")[0].name == "doodles.mp3"
    assert track_for("bright", tmp_path, key="p2")[0].name == "doodles.mp3"


def test_기록_파일이_깨졌거나_못_써도_곡은_고른다(tmp_path, music_recent):
    _touch_all(tmp_path)
    music_recent.write_text("{깨진", encoding="utf-8")
    assert track_for("calm", tmp_path, key="p1")[0].name == "projector-screen.mp3"
    blocked = tmp_path / "file"
    blocked.touch()
    assert track_for("calm", tmp_path, key="p2", recent_file=blocked / "recent.json") is not None


def test_기록은_최근_RECENT_MAX개만_남긴다(tmp_path, music_recent, monkeypatch):
    _touch_all(tmp_path)
    monkeypatch.setattr(music, "RECENT_MAX", 3)
    for i in range(5):
        track_for("calm", tmp_path, key=f"p{i}")
    assert [k for k, _ in music._read_recent(music_recent)] == ["p2", "p3", "p4"]


def test_CC_BY_곡만_출처_표기가_있고_목록과_라이선스_파일이_맞는다():
    licenses = LICENSES.read_text(encoding="utf-8")
    fetch = FETCH.read_text(encoding="utf-8")
    for t in ALL:
        assert t.name in licenses and t.name in fetch
        block = licenses.split(t.name, 1)[1].split("\n\n", 1)[0]
        cc0 = "CC0" in block.split("라이선스:", 1)[1].splitlines()[0]
        assert (t.credit == "") == cc0, t.name
        if t.credit:
            assert re.search(r"CC BY \d\.\d", t.credit) and "편집됨" in t.credit
    assert credit_for(Path("/x/enthusiast.mp3")).startswith('음악 "Enthusiast" by Tours')
    assert credit_for(Path("/x/doodles.mp3")) == "" and credit_for(Path("/x/모름.mp3")) == ""


def test_시작_초에서_60초가_남는_곡만_둔다():
    lengths = {}
    for block in LICENSES.read_text(encoding="utf-8").split("\n\n"):
        m = re.search(r"^\d+\. (\S+\.mp3).*?길이: ([\d.]+)초", block, re.S | re.M)
        if m:
            lengths[m.group(1)] = float(m.group(2))
    for t in ALL:
        if t.name in lengths:
            assert lengths[t.name] - t.start >= 60, t.name
