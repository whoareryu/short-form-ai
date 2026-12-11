"""LUT 프리셋 테스트. 만든 .cube를 실제 FFmpeg lut3d에 넣어 회색·색 화면의 평균 색이 기대 방향으로 움직이는지 본다."""

import shutil
import subprocess

import pytest

from render.luts import PRESETS, write_lut

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def mean_rgb(color: str, lut, tmp_path) -> tuple[float, float, float]:
    vf = f"lut3d=file='{lut}'," if lut else ""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=64x64:d=0.1", "-frames:v", "1",
         "-vf", f"{vf}format=rgb24", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    n = len(raw) // 3
    return tuple(sum(raw[i::3]) / n for i in range(3))


def test_presets_are_three():
    assert set(PRESETS) == {"warm", "cool", "vivid"}


def test_cube_file_shape(tmp_path):
    path = write_lut("warm", tmp_path / "warm.cube")
    lines = path.read_text().splitlines()
    assert "LUT_3D_SIZE 17" in lines
    data = [line for line in lines if line and line[0].isdigit()]
    assert len(data) == 17 ** 3
    assert all(0.0 <= float(v) <= 1.0 for line in data for v in line.split())


def test_unknown_preset_fails(tmp_path):
    with pytest.raises(ValueError, match="sepia"):
        write_lut("sepia", tmp_path / "x.cube")


@needs_ffmpeg
def test_warm_and_cool_move_red_and_blue(tmp_path):
    r0, g0, b0 = mean_rgb("0x808080", None, tmp_path)
    r, g, b = mean_rgb("0x808080", write_lut("warm", tmp_path / "w.cube"), tmp_path)
    assert r > r0 + 3 and b < b0 - 3 and abs(g - g0) <= 2
    r, g, b = mean_rgb("0x808080", write_lut("cool", tmp_path / "c.cube"), tmp_path)
    assert r < r0 - 3 and b > b0 + 3 and abs(g - g0) <= 2


@needs_ffmpeg
def test_vivid_spreads_channels_and_keeps_gray(tmp_path):
    lut = write_lut("vivid", tmp_path / "v.cube")
    before, after = mean_rgb("0xb06040", None, tmp_path), mean_rgb("0xb06040", lut, tmp_path)
    assert max(after) - min(after) > (max(before) - min(before)) * 1.08  # 채도가 오른다
    gray = mean_rgb("0x808080", lut, tmp_path)
    assert max(gray) - min(gray) <= 2  # 회색은 그대로 회색
