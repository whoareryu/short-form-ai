"""product_fidelity의 기준값 τ를 정하는 보정 세트를 만들고 잰다(로드맵 2C, 결과 docs/review-verification/commerce-ax.md).

    worker/.venv/bin/python -m harness.tools.variant_calib <out> --group 이름=사진,사진,... [--group ...]
        --backgrounds 사진,... [--holdout 이름]

- 사진은 흰 배경 가상 상품 한 장씩(FLUX 생성). BiRefNet(ONNX, CPU)으로 배경을 지우고 제품 상자를 얻는다. 모델 파일은
  studio/data/models/에 받아 두고(docs/design/third-party-assets.md) sha256을 여기서 확인한다.
- "같은 제품 다른 사진": 잘라 낸 제품을 배경마다 크기·위치·기울기·밝기·색온도를 바꿔 붙이고 JPEG로 다시 저장한다
  (2B가 제품 사진을 잘라 배경에 합성하는 방식과 같다). 같은 원본 화소라 실제로 다시 찍은 사진보다 쉬운 쌍이다.
- 같은 무리(범주) 안 다른 제품의 합성 샷은 다른 제품 쌍. 기준 사진 자르기·샷 자르기는 variant_check.square_crop과 같다.
- --holdout 무리는 τ를 정하는 데 쓰지 않고 정해진 τ의 놓침·잘못 받음 비율만 잰다.
"""

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance

from harness.checks.variant_check import eer, run_embed, square_crop
from studio import ROOT

BIREFNET = ROOT / "studio" / "data" / "models" / "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"
BIREFNET_SHA256 = "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333"  # github.com/ZhengPeng7/BiRefNet 릴리스 v1
BIREFNET_SIDE = 1024
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
SEED = 20261215


def load_birefnet():
    import onnxruntime as ort

    if hashlib.sha256(BIREFNET.read_bytes()).hexdigest() != BIREFNET_SHA256:
        raise SystemExit(f"BiRefNet 해시 다름: {BIREFNET}")
    opts = ort.SessionOptions()  # 아레나를 끄면 CPU 최대 메모리가 12.3GB에서 6.8GB로 준다(2026-12-15 측정)
    opts.enable_cpu_mem_arena = opts.enable_mem_pattern = False
    session = ort.InferenceSession(str(BIREFNET), opts, providers=["CPUExecutionProvider"])

    def matte(rgb: Image.Image) -> Image.Image:
        x = np.asarray(rgb.resize((BIREFNET_SIDE, BIREFNET_SIDE), Image.Resampling.BILINEAR), np.float32) / 255
        x = ((x - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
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


def composite(product: Image.Image, bg: Image.Image, rng: random.Random) -> tuple[Image.Image, list[float]]:
    bg = bg.convert("RGB").copy()
    bw, bh = bg.size
    p = product.rotate(rng.uniform(-8, 8), resample=Image.Resampling.BICUBIC, expand=True)
    scale = min(rng.uniform(0.3, 0.55) * bh / p.height, 0.8 * bw / p.width)
    p = p.resize((max(1, round(p.width * scale)), max(1, round(p.height * scale))), Image.Resampling.LANCZOS)
    rgb, alpha = p.convert("RGB"), p.getchannel("A")
    rgb = ImageEnhance.Brightness(rgb).enhance(rng.uniform(0.8, 1.15))
    d = rng.uniform(-0.08, 0.08)  # 색온도: 빨강·파랑을 반대로
    r, g, b = rgb.split()
    rgb = Image.merge("RGB", (r.point(lambda v: min(255, v * (1 + d))), g, b.point(lambda v: min(255, v * (1 - d)))))
    x = rng.randint(0, bw - p.width)
    y = rng.randint(min(round(0.35 * bh), bh - p.height), bh - p.height)
    bg.paste(rgb, (x, y), alpha)
    x0, y0, x1, y1 = alpha.point(lambda v: 255 if v >= 128 else 0).getbbox()
    return bg, [(x + x0) / bw, (y + y0) / bh, (x1 - x0) / bw, (y1 - y0) / bh]


def rates(pos: list[float], neg: list[float], t: float) -> dict:
    return {"false_reject": round(sum(p < t for p in pos) / len(pos), 4), "false_accept": round(sum(n >= t for n in neg) / len(neg), 4),
            "pos": len(pos), "neg": len(neg), "pos_min": round(min(pos), 4), "neg_max": round(max(neg), 4)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="variant_calib")
    ap.add_argument("out", type=Path)
    ap.add_argument("--group", action="append", required=True)
    ap.add_argument("--backgrounds", required=True)
    ap.add_argument("--holdout", default="")
    args = ap.parse_args(argv)
    rng = random.Random(SEED)
    (args.out / "comp").mkdir(parents=True, exist_ok=True)
    bgs = [Image.open(p) for p in args.backgrounds.split(",")]
    matte = load_birefnet()
    items, crops = [], []  # items[k] = (무리, 제품 번호, 종류 ref|shot, 파일, 상자)
    for spec in args.group:
        group, _, paths = spec.partition("=")
        for i, path in enumerate(paths.split(","), 1):
            product, box = cutout(Path(path), matte)
            product.save(args.out / "comp" / f"{group}-{i}-cut.png")
            items.append((group, i, "ref", path, box))
            crops.append(square_crop(Image.open(path), box))
            for j, bg in enumerate(bgs, 1):
                shot, sbox = composite(product, bg, rng)
                name = args.out / "comp" / f"{group}-{i}-bg{j}.jpg"
                shot.save(name, quality=80)
                shot = Image.open(name)
                items.append((group, i, "shot", str(name), sbox))
                crops.append(square_crop(shot, sbox))
    del matte  # BiRefNet 세션을 내린 뒤 임베딩 프로세스를 띄운다
    emb = run_embed(crops)
    pairs = {m: {} for m in emb}  # 모델 -> 무리 -> ([같은 제품], [다른 제품])
    for a, (ga, ia, ka, _, _) in enumerate(items):
        if ka != "ref":
            continue
        for b, (gb, ib, kb, _, _) in enumerate(items):
            if kb != "shot" or gb != ga:
                continue
            for m, e in emb.items():
                pos, neg = pairs[m].setdefault(ga, ([], []))
                (pos if ib == ia else neg).append(float(e[a] @ e[b]))
    result = {"items": [{"group": g, "product": i, "kind": k, "path": p, "box": [round(v, 4) for v in box]} for g, i, k, p, box in items],
              "models": {}}
    for m, groups in pairs.items():
        fit = [g for g in groups if g != args.holdout]
        pos = [s for g in fit for s in groups[g][0]]
        neg = [s for g in fit for s in groups[g][1]]
        tau, rate = eer(pos, neg)
        result["models"][m] = {"tau": round(tau, 4), "eer": round(rate, 4), "fit": rates(pos, neg, tau),
                               "groups": {g: {"eer_own": round(eer(*groups[g])[1], 4), "tau_own": round(eer(*groups[g])[0], 4),
                                              **rates(*groups[g], tau)} for g in groups}}
    (args.out / "calib.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result["models"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
