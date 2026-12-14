"""색감 프리셋. EDL `filter`가 프리셋 id다. docs/design/worker-style-assets.md 5장.

처음에는 17×17×17 .cube를 `lut3d`로 입혔으나 1080×1920 프레임마다 3D 보간이 렌더의 절반 넘게 걸려(2026-12-14 측정,
docs/review-verification/worker-gpu-pc.md) 같은 수식을 가벼운 필터로 낸다.
- warm·cool: 채널마다 거듭제곱 곡선이라 채널별 1D 표(`lutrgb`)로 같다.
- vivid: 밝기(bt709 가중치 l)를 두고 채도만 1.15배, 곧 l + 1.15(c - l). 채널마다 선형이라 RGB 3×3 행렬
  (`colorchannelmixer`)로 같다. YUV `eq=saturation`은 회색이 2~3 틀어져서 쓰지 않는다.
"""


def _saturation(k: float) -> str:
    """l + k(c - l)의 RGB 행렬. 행 o의 열 c 계수 = (1-k)·가중치[c] + (o == c이면 k)."""
    weights = {"r": 0.2126, "g": 0.7152, "b": 0.0722}
    terms = [f"{o}{c}={(1 - k) * w + (k if o == c else 0):.5f}" for o in "rgb" for c, w in weights.items()]
    return "colorchannelmixer=" + ":".join(terms)


PRESETS = {
    "warm": "lutrgb=r='255*pow(val/255,0.9)':b='255*pow(val/255,1.12)'",  # 빨강 조금 올리고 파랑 조금 내린다
    "cool": "lutrgb=r='255*pow(val/255,1.12)':b='255*pow(val/255,0.9)'",
    "vivid": _saturation(1.15),
}


def color_filter(preset: str) -> str:
    """프리셋 id의 FFmpeg 필터. 모르는 id면 ValueError(렌더 실패)."""
    if preset not in PRESETS:
        raise ValueError(f"모르는 색감 프리셋: {preset}")
    return PRESETS[preset]
