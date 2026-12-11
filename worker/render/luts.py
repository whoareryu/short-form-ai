"""LUT 프리셋. 17×17×17 .cube를 numpy로 만들어 렌더 때 작업 폴더에 쓴다(저장소에 파일을 넣지 않는다).

EDL `filter`가 프리셋 id다. docs/design/worker-style-assets.md 5장.
"""

from pathlib import Path

import numpy as np

SIZE = 17


def _warm(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return np.stack([r ** 0.9, g, b ** 1.12], axis=-1)  # 빨강 조금 올리고 파랑 조금 내린다


def _cool(rgb: np.ndarray) -> np.ndarray:
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return np.stack([r ** 1.12, g, b ** 0.9], axis=-1)


def _vivid(rgb: np.ndarray) -> np.ndarray:
    luma = rgb @ np.array([0.2126, 0.7152, 0.0722])
    return luma[..., None] + 1.15 * (rgb - luma[..., None])  # 밝기는 두고 채도만 1.15배


PRESETS = {"warm": _warm, "cool": _cool, "vivid": _vivid}


def write_lut(preset: str, path: Path) -> Path:
    """프리셋 id의 .cube를 path에 쓴다. 모르는 id면 ValueError(렌더 실패)."""
    if preset not in PRESETS:
        raise ValueError(f"모르는 LUT 프리셋: {preset}")
    axis = np.linspace(0.0, 1.0, SIZE)
    b, g, r = np.meshgrid(axis, axis, axis, indexing="ij")  # .cube는 빨강이 가장 빨리 바뀐다
    out = np.clip(PRESETS[preset](np.stack([r, g, b], axis=-1)), 0.0, 1.0).reshape(-1, 3)
    lines = [f"TITLE \"cutpick {preset}\"", f"LUT_3D_SIZE {SIZE}"] + [f"{x:.6f} {y:.6f} {z:.6f}" for x, y, z in out]
    path.write_text("\n".join(lines) + "\n")
    return path
