"""변형 장면 사진(로드맵 2B, 4장 4단계): FLUX 배경 위에 잘라 낸 제품 사진을 붙인다.

- 사진 생성은 devlog 가상 상품 릴스와 같은 FLUX.1-schnell 스크립트(devlog/imagegen/gen.py, 별도 venv)를 경로로 부른다.
  도는 동안 작업자·devlog와 같은 GPU 잠금(runner.gpu_lock.gpu_lock_wait)을 잡고, 끝나면 프로세스와
  함께 VRAM이 돌아간다.
- 제품 배경 제거는 2C 검사·보정과 같은 BiRefNet(ONNX, CPU)을 쓴다(studio.gen.matte.load_birefnet, cutout).
  제품은 생성하지 않고 기준 사진 화소를 그대로 붙여 모양·색이 바뀌지 않는다.
"""

import json
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from studio import ROOT
from studio.gen.i2v import gpu_lock
from studio.gen.matte import cutout, load_birefnet

IMAGEGEN_PY = ROOT / "devlog" / "imagegen" / ".venv" / "bin" / "python"  # 별도 venv(운영 PC에 설치). 코드는 부르지 않는다
IMAGEGEN = ROOT / "devlog" / "imagegen" / "gen.py"

STYLE = ", no people, no hands, no text, no letters, no logos, no watermark"
PRODUCT_STYLE = (", isolated on a plain pure white background, centered, the whole product visible, "
                 "professional commercial product photography, soft even light, sharp focus" + STYLE)
BACKGROUND_STYLE = (", empty surface in the center foreground with nothing on it, plenty of empty space, "
                    "product photography backdrop, soft natural light, shallow depth of field" + STYLE)
VIEWS = ("eye-level view", "slightly high angle view", "close-up of the empty surface, strong background bokeh")
# 장면마다 제품 자리: (가운데 x, 밑변 y, 높이) 화면 비율. 세로 3:4 사진을 9:16으로 가운데 자르므로(scene_frame)
# 가로 0.125~0.875 안에 둔다
PLACES = ((0.5, 0.80, 0.42), (0.44, 0.84, 0.36), (0.56, 0.88, 0.50))
MAX_WIDTH = 0.45  # 제품 폭 상한(화면 폭 비율)


def flux(prompts: list[str], seed: int, folder: Path, run=subprocess.run, lock=gpu_lock) -> tuple[list[Path], float, float]:
    """(사진들 folder/shot-n.png, 잠금 대기 초, 생성 초). 사진 n의 seed는 seed + n(gen.py)."""
    folder.mkdir(parents=True, exist_ok=True)
    spec = folder / "spec.json"
    spec.write_text(json.dumps({"seed": seed, "prompts": prompts}), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}  # devlog/promoreel.py make_photos와 같다
    asked = time.monotonic()
    with lock():
        got = time.monotonic()
        run([str(IMAGEGEN_PY), str(IMAGEGEN), str(spec), str(folder)], check=True, env=env)
        done = time.monotonic()
    photos = [folder / f"shot-{n}.png" for n in range(1, len(prompts) + 1)]
    missing = [p.name for p in photos if not p.is_file()]
    if missing:
        raise RuntimeError(f"사진이 만들어지지 않았다: {missing}")
    return photos, got - asked, done - got


def load_matte() -> Callable[[Image.Image], Image.Image]:
    return load_birefnet()  # 2C(#52). torch 없이 onnxruntime CPU


def cut(photo: Path, matte: Callable[[Image.Image], Image.Image]) -> tuple[Image.Image, list[float]]:
    """(배경을 지운 RGBA 제품, 원본 안 제품 상자). 2C 보정 세트와 같은 자르기."""
    return cutout(photo, matte)


def ground_shadow(alpha: Image.Image, x: int, y: int, size: tuple[int, int]) -> Image.Image:
    """상품 바닥에 붙는 그림자 층(L, 배경 크기, 값이 클수록 어둡다). 상품이 (x, y)에 붙을 때 바닥(알파 0.5 이상 맨 아랫줄)
    폭과 위치에 맞춘다: 바닥선에 짙고 좁은 접촉 그림자, 그 아래로 넓고 옅은 그림자. 바닥선 위로는 바닥 폭의 4% 안에서
    옅어져 상품 옆으로 번져 오르지 않는다(2026-12-17: 예전 타원은 바닥과 떨어져 상품이 떠 보였다)."""
    solid = np.asarray(alpha) >= 128
    rows = np.flatnonzero(solid.any(axis=1))
    if rows.size == 0:
        return Image.new("L", size, 0)
    last = int(rows[-1])
    band = solid[max(int(rows[0]), last - max(2, round(alpha.height * 0.03))):last + 1].any(axis=0)  # 바닥 띠의 가로 범위
    cols = np.flatnonzero(band)
    left, right, floor = x + int(cols[0]), x + int(cols[-1]) + 1, y + last + 1
    w, mid = right - left, (left + right) / 2
    soft, contact = Image.new("L", size, 0), Image.new("L", size, 0)
    ImageDraw.Draw(soft).ellipse((mid - w * 0.7, floor - w * 0.04, mid + w * 0.7, floor + w * 0.2), fill=140)
    ImageDraw.Draw(contact).ellipse((mid - w * 0.48, floor - w * 0.05, mid + w * 0.48, floor + w * 0.08), fill=190)
    layer = ImageChops.lighter(soft.filter(ImageFilter.GaussianBlur(max(2, w * 0.08))),
                               contact.filter(ImageFilter.GaussianBlur(max(1, w * 0.035))))
    fade = np.clip((np.arange(size[1]) - (floor - w * 0.04)) / (w * 0.04), 0, 1)  # 바닥선 위로는 서서히 0(곧은 경계 없이)
    return Image.fromarray((np.asarray(layer, np.float32) * fade[:, None]).round().astype(np.uint8))


def place(product: Image.Image, background: Image.Image, view: int) -> tuple[Image.Image, list[float]]:
    """제품(RGBA)을 배경 위 view번째 자리에 그림자와 함께 붙인다. (장면 RGB, 장면 안 제품 상자 [x, y, w, h] 비율)."""
    bg = background.convert("RGB").copy()
    bw, bh = bg.size
    cx, bottom, height = PLACES[view % len(PLACES)]
    scale = min(height * bh / product.height, MAX_WIDTH * bw / product.width)
    p = product.resize((max(1, round(product.width * scale)), max(1, round(product.height * scale))),
                       Image.Resampling.LANCZOS)
    x, y = round(cx * bw - p.width / 2), round(bottom * bh - p.height)
    alpha = p.getchannel("A")
    bg.paste((0, 0, 0), (0, 0, bw, bh), ground_shadow(alpha, x, y, bg.size))
    bg.paste(p.convert("RGB"), (x, y), alpha)
    x0, y0, x1, y1 = alpha.point(lambda v: 255 if v >= 128 else 0).getbbox()
    return bg, [round((x + x0) / bw, 4), round((y + y0) / bh, 4), round((x1 - x0) / bw, 4), round((y1 - y0) / bh, 4)]
