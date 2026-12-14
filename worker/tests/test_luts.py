"""색감 프리셋 테스트. 필터를 실제 FFmpeg에 넣어 회색·색 화면의 평균 색이 기대 방향으로 움직이는지,
예전 .cube(lut3d)와 같은 색을 내는지 본다."""

import shutil
import subprocess

import numpy as np
import pytest

from render.luts import PRESETS, color_filter

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def mean_rgb(color: str, look: str | None) -> tuple[float, float, float]:
    vf = f"{look}," if look else ""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=64x64:d=0.1", "-frames:v", "1",
         "-vf", f"format=yuv420p,{vf}format=rgb24", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    n = len(raw) // 3
    return tuple(sum(raw[i::3]) / n for i in range(3))


def test_presets_are_three():
    assert set(PRESETS) == {"warm", "cool", "vivid"}


def test_unknown_preset_fails():
    with pytest.raises(ValueError, match="sepia"):
        color_filter("sepia")


@needs_ffmpeg
def test_warm_and_cool_move_red_and_blue():
    r0, g0, b0 = mean_rgb("0x808080", None)
    r, g, b = mean_rgb("0x808080", color_filter("warm"))
    assert r > r0 + 3 and b < b0 - 3 and abs(g - g0) <= 2
    r, g, b = mean_rgb("0x808080", color_filter("cool"))
    assert r < r0 - 3 and b > b0 + 3 and abs(g - g0) <= 2


@needs_ffmpeg
def test_vivid_spreads_channels_and_keeps_gray():
    before, after = mean_rgb("0xb06040", None), mean_rgb("0xb06040", color_filter("vivid"))
    assert max(after) - min(after) > (max(before) - min(before)) * 1.08  # 채도가 오른다
    gray = mean_rgb("0x808080", color_filter("vivid"))
    assert max(gray) - min(gray) <= 2  # 회색은 그대로 회색


def _cube(fn, path):
    """예전 방식(17³ .cube)을 테스트 안에서 만든다: 같은 수식이 같은 색을 내는지 비교용."""
    axis = np.linspace(0.0, 1.0, 17)
    b, g, r = np.meshgrid(axis, axis, axis, indexing="ij")
    out = np.clip(fn(np.stack([r, g, b], axis=-1)), 0.0, 1.0).reshape(-1, 3)
    path.write_text("LUT_3D_SIZE 17\n" + "\n".join(f"{x:.6f} {y:.6f} {z:.6f}" for x, y, z in out) + "\n")
    return path


OLD = {
    "warm": lambda c: np.stack([c[..., 0] ** 0.9, c[..., 1], c[..., 2] ** 1.12], axis=-1),
    "cool": lambda c: np.stack([c[..., 0] ** 1.12, c[..., 1], c[..., 2] ** 0.9], axis=-1),
    "vivid": lambda c: (luma := (c @ np.array([0.2126, 0.7152, 0.0722]))[..., None]) + 1.15 * (c - luma),
}


@needs_ffmpeg
@pytest.mark.parametrize("preset", sorted(PRESETS))
def test_same_colors_as_old_cube(preset, tmp_path):
    cube = _cube(OLD[preset], tmp_path / f"{preset}.cube")
    for color in ("0x808080", "0xb06040", "0x3050c0", "0xe0d0a0", "0x202830"):
        new, old = mean_rgb(color, color_filter(preset)), mean_rgb(color, f"lut3d=file='{cube}'")
        assert max(abs(a - b) for a, b in zip(new, old)) <= 3, (color, new, old)
