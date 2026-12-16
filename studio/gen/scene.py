"""변형 장면 사진(로드맵 2B, 4장 4단계): FLUX 배경 위에 잘라 낸 제품 사진을 붙인다.

- 사진 생성은 devlog 가상 상품 릴스와 같은 FLUX.1-schnell 스크립트(devlog/imagegen/gen.py, 별도 venv)를 경로로 부른다.
  도는 동안 작업자·devlog와 같은 GPU 잠금(studio.gen.i2v.gpu_lock, /tmp/cutpick-gpu.lock)을 잡고, 끝나면 프로세스와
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

from PIL import Image, ImageDraw, ImageFilter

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


def place(product: Image.Image, background: Image.Image, view: int) -> tuple[Image.Image, list[float]]:
    """제품(RGBA)을 배경 위 view번째 자리에 그림자와 함께 붙인다. (장면 RGB, 장면 안 제품 상자 [x, y, w, h] 비율)."""
    bg = background.convert("RGB").copy()
    bw, bh = bg.size
    cx, bottom, height = PLACES[view % len(PLACES)]
    scale = min(height * bh / product.height, MAX_WIDTH * bw / product.width)
    p = product.resize((max(1, round(product.width * scale)), max(1, round(product.height * scale))),
                       Image.Resampling.LANCZOS)
    x, y = round(cx * bw - p.width / 2), round(bottom * bh - p.height)
    shadow = Image.new("L", bg.size, 0)  # 밑변에 납작한 타원 그림자
    sh = max(4, round(p.width * 0.12))
    ImageDraw.Draw(shadow).ellipse((x + p.width * 0.05, y + p.height - sh / 2, x + p.width * 0.95, y + p.height + sh / 2),
                                   fill=110)
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, sh // 2)))
    bg.paste((0, 0, 0), (0, 0, bw, bh), shadow)
    alpha = p.getchannel("A")
    bg.paste(p.convert("RGB"), (x, y), alpha)
    x0, y0, x1, y1 = alpha.point(lambda v: 255 if v >= 128 else 0).getbbox()
    return bg, [round((x + x0) / bw, 4), round((y + y0) / bh, 4), round((x1 - x0) / bw, 4), round((y1 - y0) / bh, 4)]
