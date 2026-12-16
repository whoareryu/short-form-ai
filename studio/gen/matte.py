"""제품 배경 제거(로드맵 2C): BiRefNet(ONNX, CPU)과 그것으로 자른 제품.

2B 변형 장면(studio/gen/scene.py)과 2C 검사·보정(harness/checks/variant_check.py, harness/tools/variant_calib.py)이
같은 자르기를 쓴다. 모델 파일은 studio/data/models/에 받아 두고(docs/design/third-party-assets.md) sha256을 확인한다.
torch 없이 onnxruntime CPU로 돌고, onnxruntime은 쓸 때만 불러온다.
"""

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

from studio import ROOT

BIREFNET = ROOT / "studio" / "data" / "models" / "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"
BIREFNET_SHA256 = "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333"  # github.com/ZhengPeng7/BiRefNet 릴리스 v1
BIREFNET_SIDE = 1024
BIREFNET_MEAN, BIREFNET_STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)


def load_birefnet():
    """BiRefNet(ONNX, CPU) 배경 제거. matte(RGB 그림) -> 알파(L, 같은 크기)."""
    import onnxruntime as ort

    if hashlib.sha256(BIREFNET.read_bytes()).hexdigest() != BIREFNET_SHA256:
        raise SystemExit(f"BiRefNet 해시 다름: {BIREFNET}")
    opts = ort.SessionOptions()  # 아레나를 끄면 CPU 최대 메모리가 12.3GB에서 6.8GB로 준다(2026-12-15 측정)
    opts.enable_cpu_mem_arena = opts.enable_mem_pattern = False
    session = ort.InferenceSession(str(BIREFNET), opts, providers=["CPUExecutionProvider"])

    def matte(rgb: Image.Image) -> Image.Image:
        x = np.asarray(rgb.resize((BIREFNET_SIDE, BIREFNET_SIDE), Image.Resampling.BILINEAR), np.float32) / 255
        x = ((x - BIREFNET_MEAN) / BIREFNET_STD).transpose(2, 0, 1)[None].astype(np.float32)
        logit = session.run(None, {session.get_inputs()[0].name: x})[-1][0, 0]
        alpha = (255 / (1 + np.exp(-logit))).astype(np.uint8)
        return Image.fromarray(alpha).resize(rgb.size, Image.Resampling.BILINEAR)

    return matte


def cutout(path: Path, matte) -> tuple[Image.Image, list[float]]:
    """배경을 지운 RGBA 제품과 원본 안 제품 상자(화면 비율, 알파 0.5 이상인 곳)."""
    rgb = Image.open(path).convert("RGB")
    alpha = matte(rgb)
    w, h = rgb.size
    x0, y0, x1, y1 = alpha.point(lambda v: 255 if v >= 128 else 0).getbbox()
    product = rgb.copy()
    product.putalpha(alpha)
    return product.crop((x0, y0, x1, y1)), [x0 / w, y0 / h, (x1 - x0) / w, (y1 - y0) / h]
