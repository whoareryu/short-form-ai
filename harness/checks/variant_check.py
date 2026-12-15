"""변형 영상 품질 검사(로드맵 2C, docs/plans/commerce-ax-roadmap.md 5장). 변형 한 편의 목록(JSON)을 판정한다.

    worker/.venv/bin/python -m harness.checks.variant_check <variant.json> [--json OUT] [--threshold 이름=값]

목록(경로는 목록 파일 기준, 상자는 화면 비율 [x, y, w, h]):
    {"product": {"image": "product.png", "box": [0.2, 0.1, 0.6, 0.8]},  # 기준 제품 사진. box를 빼면 사진 전체
     "shots": [{"image": "shot-1.png", "box": [...]}],                 # 제품이 나오는 샷 화면과 그 안의 제품 영역
     "video": "variant.mp4",                                          # 얼굴을 볼 완성 영상
     "characters": ["face.png"],                                      # 캐릭터 기준 얼굴(없으면 사람이 나오면 안 된다)
     "character_spans": [[0.0, 4.5]]}                                 # 캐릭터가 나와야 하는 구간(초). 빼면 영상 전체

- product_fidelity: 샷이 "DINOv2 CLS 코사인 ≥ product_tau 이면서 색 거리 ≤ color_tau"인 비율(기준 0.90). 색 거리는
  제품 상자 안 BiRefNet 마스크 화소의 Lab 히스토그램 바타차리야 거리. 두 문턱 모두 보정 세트의 동일 오류율 지점
  (docs/review-verification/commerce-ax.md 2C)
- face_consistency: 캐릭터 구간 표본 프레임(초당 5장) 가운데 또렷한 얼굴 하나가 캐릭터 기준 얼굴과 SFace 코사인
  0.363(worker/faces/tracks.py 같은 사람 기준) 이상인 프레임 비율(기준 0.90). 캐릭터가 없으면 재지 않는다
- unknown_faces: 어느 캐릭터와도 0.363 미만인 또렷한 얼굴이 나온 표본 프레임 수(기준 0). 작거나 가장자리에 걸린
  얼굴(faces.tracks.is_clear가 아닌 얼굴)은 판정하지 못해 세지 않는다
- clip_i(기록만): 같은 영역의 SigLIP 이미지 코사인. CLIP 가중치는 모델 카드가 배포 용도를 범위 밖으로 적어 쓰지 않는다

DINOv2·SigLIP은 torch가 있는 devlog/imagegen/.venv에서 CPU로 돈다(이 파일을 --embed로 다시 부른다). 얼굴은
worker/.venv의 YuNet·SFace(faces.models, cv2 CPU)로, 배경 제거는 BiRefNet ONNX(CPU, 그림당 약 15초, 최대 6.8GB)로
본다. GPU 잠금 밖에서 돌도록 GPU를 숨긴다(CUDA_VISIBLE_DEVICES). DINOv2만으로는 모양이 같고 색만 다른 제품을 가르지
못해(같은 기록 2C) 색 비교를 더했다(사용자 결정 2026-12-15).
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import numpy as np
from PIL import Image

from studio import ROOT

from faces.tracks import SAMPLE_FPS, SPLIT_SIM, is_clear

THRESHOLDS = {"product_fidelity": 0.90, "face_consistency": 0.90, "unknown_faces": 0,
              "product_tau": 0.6656,  # 2C 보정 세트 동일 오류율 지점(docs/review-verification/commerce-ax.md 2C)
              "color_tau": 0.7369,  # 같은 보정 세트, DINOv2가 받은 다른 제품 쌍과 같은 제품 쌍의 동일 오류율 지점
              "face_sim": SPLIT_SIM}
# 색 비교: 제품 마스크 안 Lab 히스토그램(L 3칸 × a 6칸 × b 6칸). 후보 13개 가운데 맞춤 세트 동일 오류율이 가장 낮은 둘
# (3×6×6, 4×8×8 바타차리야, 0.0886)이 같아서 밝기·색온도에 덜 민감한 거친 칸을 골랐다
COLOR_BINS = (3, 6, 6)
COLOR_RANGE = [(0.0, 100.0), (-60.0, 60.0), (-60.0, 60.0)]
AT_MOST = {"unknown_faces"}  # 값이 기준 이하여야 통과
METRICS = ("product_fidelity", "face_consistency", "unknown_faces")
CROP = 224
MODELS = {"dino": ("facebook/dinov2-base", "f9e44c814b77203eaa57a6bdbbd535f21ede1415"),
          "clip_i": ("google/siglip-base-patch16-224", "7fd15f0689c79d79e38b1c2e2e2370a7bf2761ed")}
BIREFNET = ROOT / "studio" / "data" / "models" / "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"
BIREFNET_SHA256 = "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333"  # github.com/ZhengPeng7/BiRefNet 릴리스 v1
BIREFNET_SIDE = 1024
BIREFNET_MEAN, BIREFNET_STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
SRGB_TO_XYZ = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
D65 = np.array([0.95047, 1.0, 1.08883])
EMBED_PYTHON = ROOT / "devlog" / "imagegen" / ".venv" / "bin" / "python"

Matte = Callable[[Image.Image], Image.Image]  # RGB 그림 -> 제품 알파(L)
ImageEmbed = Callable[[list[Image.Image]], dict[str, np.ndarray]]  # 정사각 자른 그림들 -> {"dino": (N, D), "clip_i": ...}
Frames = Callable[[Path], Iterable[tuple[float, np.ndarray]]]  # 영상 -> (초, RGB 프레임)


def square_crop(image: Image.Image, box: list[float] | None) -> Image.Image:
    """상자 가운데를 중심으로 긴 변 길이의 정사각형을 화면 안에서 잘라 CROP×CROP으로. 제품 비율을 찌그러뜨리지 않는다."""
    w, h = image.size
    x, y, bw, bh = box or (0.0, 0.0, 1.0, 1.0)
    side = min(max(bw * w, bh * h), w, h)
    cx, cy = (x + bw / 2) * w, (y + bh / 2) * h
    left = min(max(cx - side / 2, 0), w - side)
    top = min(max(cy - side / 2, 0), h - side)
    return image.convert("RGB").crop((round(left), round(top), round(left + side), round(top + side))).resize(
        (CROP, CROP), Image.Resampling.BICUBIC)


def embed_images(images: list[Image.Image]) -> dict[str, np.ndarray]:
    """DINOv2 CLS(pooler)와 SigLIP 이미지 임베딩, 길이 1. torch가 있는 venv에서만 돈다."""
    import torch
    from transformers import AutoImageProcessor, AutoModel

    torch.manual_seed(0)
    out = {}
    for key, (repo, rev) in MODELS.items():
        proc = AutoImageProcessor.from_pretrained(repo, revision=rev)
        model = AutoModel.from_pretrained(repo, revision=rev).eval()
        vecs = []
        with torch.inference_mode():
            for i in range(0, len(images), 32):
                if key == "dino":  # 이미 CROP 정사각이라 크기 바꾸기·가운데 자르기를 끈다(DINOv2 패치 14의 배수)
                    px = proc(images=images[i:i + 32], do_resize=False, do_center_crop=False, return_tensors="pt")
                    v = model(pixel_values=px["pixel_values"]).pooler_output
                else:
                    px = proc(images=images[i:i + 32], return_tensors="pt")
                    v = model.get_image_features(pixel_values=px["pixel_values"])
                    v = getattr(v, "pooler_output", v)
                vecs.append(torch.nn.functional.normalize(v.float(), dim=-1).numpy())
        out[key] = np.concatenate(vecs)
    return out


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


def run_embed(images: list[Image.Image]) -> dict[str, np.ndarray]:
    """embed_images를 devlog/imagegen/.venv에서 돌린다(worker/.venv에는 torch가 없다)."""
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for n, im in enumerate(images):
            paths.append(Path(tmp) / f"{n}.png")
            im.save(paths[-1])
        out = Path(tmp) / "embeds.npz"
        subprocess.run([str(EMBED_PYTHON), "-m", "harness.checks.variant_check", "--embed", str(out), *map(str, paths)],
                       check=True, cwd=ROOT)
        with np.load(out) as z:
            return {k: z[k] for k in z.files}


def video_frames(video: Path) -> Iterator[tuple[float, np.ndarray]]:
    from faces.video import sample_frames
    from media.probe import probe

    for n, frame in enumerate(sample_frames(video, probe(video), SAMPLE_FPS)):
        yield n / SAMPLE_FPS, frame


def box_crop(image: Image.Image, box: list[float] | None) -> Image.Image:
    w, h = image.size
    x, y, bw, bh = box or (0.0, 0.0, 1.0, 1.0)
    return image.convert("RGB").crop((round(x * w), round(y * h), round((x + bw) * w), round((y + bh) * h)))


def lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB(0~255, (N, 3)) -> CIE Lab(D65)."""
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ SRGB_TO_XYZ.T / D65
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], 1)


def color_hist(crop: Image.Image, alpha: Image.Image) -> np.ndarray:
    """제품 마스크(알파 0.5 이상) 안 화소의 Lab 히스토그램(COLOR_BINS, 합 1)."""
    rgb = np.asarray(crop.convert("RGB"), np.float64).reshape(-1, 3)
    inside = np.asarray(alpha, np.uint8).reshape(-1) >= 128
    lo, hi = [r[0] for r in COLOR_RANGE], [r[1] - 1e-6 for r in COLOR_RANGE]  # 범위 밖(아주 짙은 색)은 끝 칸에 넣는다
    h, _ = np.histogramdd(np.clip(lab(rgb[inside]), lo, hi), bins=COLOR_BINS, range=COLOR_RANGE)
    return h.ravel() / max(h.sum(), 1.0)


def color_distance(a: np.ndarray, b: np.ndarray) -> float:
    """바타차리야 거리 √(1 - Σ√(a·b)): 0이면 같은 분포, 1이면 겹침 없음."""
    return float(np.sqrt(max(0.0, 1.0 - np.sqrt(a * b).sum())))


def product_scores(manifest: dict, base: Path, image_embed: ImageEmbed, matte: Matte | None, t: dict) -> tuple[list[dict], float]:
    ref = manifest["product"]
    images = [(Image.open(base / ref["image"]), ref.get("box"))] + [(Image.open(base / s["image"]), s["box"]) for s in manifest["shots"]]
    emb = image_embed([square_crop(im, box) for im, box in images])
    crops = [box_crop(im, box) for im, box in images]
    matte = matte or load_birefnet()  # 임베딩 프로세스가 끝난 뒤에 올린다(CPU 메모리 6.8GB)
    hists = [color_hist(c, matte(c)) for c in crops]
    shots = []
    for n, s in enumerate(manifest["shots"], 1):
        dino = float(emb["dino"][0] @ emb["dino"][n])
        color = color_distance(hists[0], hists[n])
        shots.append({"image": s["image"], "dino": round(dino, 4), "color": round(color, 4),
                      "clip_i": round(float(emb["clip_i"][0] @ emb["clip_i"][n]), 4),
                      "passed": dino >= t["product_tau"] and color <= t["color_tau"]})
    value = sum(s["passed"] for s in shots) / len(shots) if shots else 0.0
    return shots, value


def face_scores(manifest: dict, base: Path, faces, frames: Frames, sim: float) -> tuple[dict, list[str]]:
    detect, embed = faces
    problems, chars = [], []
    for name in manifest.get("characters", []):
        rgb = np.asarray(Image.open(base / name).convert("RGB"))
        clear = [d for d in detect(rgb) if is_clear(d, rgb.shape[1], rgb.shape[0])]
        if clear:
            chars.append(embed(rgb, max(clear, key=lambda d: d.w * d.h)))
        else:
            problems.append(f"{name}: 또렷한 기준 얼굴 없음")
    spans = manifest.get("character_spans") or [[0.0, float("inf")]]
    in_span = matched = unknown = 0
    for t, rgb in frames(base / manifest["video"]):
        clear = [d for d in detect(rgb) if is_clear(d, rgb.shape[1], rgb.shape[0])]
        best = [max((float(embed(rgb, d) @ c) for c in chars), default=-1.0) for d in clear]
        if manifest.get("characters") and any(a <= t <= b for a, b in spans):
            in_span += 1
            matched += any(s >= sim for s in best)
        if any(s < sim for s in best):
            unknown += 1
            problems.append(f"{t:.1f}초: 모르는 얼굴(최고 코사인 {min(best):.3f})")
    consistency = None
    if manifest.get("characters"):
        consistency = matched / in_span if in_span and chars else 0.0
        if not in_span:
            problems.append("캐릭터 구간에 표본 프레임 없음")
    return {"face_consistency": consistency, "unknown_faces": unknown, "character_frames": in_span}, problems


def check(path: Path, thresholds: dict = THRESHOLDS, image_embed: ImageEmbed = run_embed, faces=None,
          frames: Frames = video_frames, matte: Matte | None = None) -> dict:
    """faces는 (detect, embed). 빼면 faces.models.load_models()로 YuNet·SFace를 올린다. matte를 빼면 BiRefNet."""
    t = THRESHOLDS | thresholds
    manifest = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    problems = {}
    shots, fidelity = product_scores(manifest, base, image_embed, matte, t)
    if not shots:
        problems["product"] = ["제품 샷 없음"]
    elif low := [f"{s['image']}: DINOv2 {s['dino']}, 색 거리 {s['color']}" for s in shots if not s["passed"]]:
        problems["product"] = low
    if faces is None:
        from faces.models import load_models

        faces = load_models()
        if faces is None:
            raise SystemExit("얼굴 모델 없음: worker/scripts/fetch_models.sh")
    face, face_problems = face_scores(manifest, base, faces, frames, t["face_sim"])
    if face_problems:
        problems["faces"] = face_problems
    values = {"product_fidelity": round(fidelity, 4), "face_consistency": face["face_consistency"],
              "unknown_faces": face["unknown_faces"]}
    metrics = {}
    for k in METRICS:
        v = values[k]
        if v is None:  # 캐릭터가 없는 편은 얼굴 일관성을 재지 않는다
            metrics[k] = {"value": None, "threshold": t[k], "passed": True}
        else:
            metrics[k] = {"value": round(v, 4), "threshold": t[k], "passed": v <= t[k] if k in AT_MOST else v >= t[k]}
    failed = [k for k, m in metrics.items() if not m["passed"]]
    clip = [s["clip_i"] for s in shots]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics, "shots": shots,
            "clip_i_mean": round(sum(clip) / len(clip), 4) if clip else None,
            "character_frames": face["character_frames"], "problems": problems}


def eer(pos: list[float], neg: list[float]) -> tuple[float, float]:
    """같은 제품 쌍(pos)과 다른 제품 쌍(neg) 점수에서 동일 오류율 지점 (기준값, 오류율).
    후보는 이웃한 점수의 가운데. 놓침 비율(pos < 기준)과 잘못 받음 비율(neg ≥ 기준)의 차가 가장 작고, 같으면 둘의 합이
    가장 작은 후보들 가운데 가운데 것을 고른다(완전히 갈리면 두 무리 사이 틈의 한가운데 근처)."""
    scores = sorted(set(pos) | set(neg))
    cands = [scores[0] - 1e-6] + [(a + b) / 2 for a, b in zip(scores, scores[1:])] + [scores[-1] + 1e-6]

    def rates(t: float) -> tuple[float, float]:
        return sum(p < t for p in pos) / len(pos), sum(n >= t for n in neg) / len(neg)

    keyed = [(abs(fr - fa), fr + fa, t) for t in cands for fr, fa in [rates(t)]]
    best = min(k[:2] for k in keyed)
    ties = [k[2] for k in keyed if k[:2] == best]
    t = ties[len(ties) // 2] if len(ties) % 2 else (ties[len(ties) // 2 - 1] + ties[len(ties) // 2]) / 2
    frr, far = rates(t)
    return t, (frr + far) / 2


def _threshold(text: str) -> tuple[str, float]:
    name, _, value = text.partition("=")
    if name not in THRESHOLDS:
        raise argparse.ArgumentTypeError(f"모르는 지표: {name}")
    return name, float(value)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--embed"]:  # devlog/imagegen/.venv에서 run_embed가 부른다: --embed OUT.npz 그림...
        np.savez(argv[1], **embed_images([Image.open(p).convert("RGB") for p in argv[2:]]))
        return 0
    os.environ["CUDA_VISIBLE_DEVICES"] = ""  # onnxruntime·torch를 부르기 전에: 얼굴 검출도 CPU(cv2)로
    p = argparse.ArgumentParser(prog="variant_check")
    p.add_argument("manifest", type=Path)
    p.add_argument("--json", type=Path)
    p.add_argument("--threshold", type=_threshold, action="append", default=[])
    args = p.parse_args(argv)
    result = check(args.manifest, dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
