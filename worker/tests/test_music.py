"""배경음악 목록 테스트. 임시 폴더에 빈 파일을 만들어 확인한다."""

import pytest

from render.music import track_for


def test_파일이_있으면_경로와_시작_초(tmp_path):
    for name in ("projector-screen.mp3", "doodles.mp3", "pop-city.mp3"):
        (tmp_path / name).touch()
    assert track_for("calm", tmp_path) == (tmp_path / "projector-screen.mp3", 6.0)
    assert track_for("bright", tmp_path) == (tmp_path / "doodles.mp3", 0.0)
    assert track_for("upbeat", tmp_path) == (tmp_path / "pop-city.mp3", 0.0)


def test_파일이_없으면_None(tmp_path):
    assert track_for("calm", tmp_path) is None


def test_모르는_분위기는_ValueError(tmp_path):
    with pytest.raises(ValueError):
        track_for("sad", tmp_path)
