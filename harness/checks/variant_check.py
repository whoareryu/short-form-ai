"""변형 영상 품질 검사(로드맵 2C, docs/plans/commerce-ax-roadmap.md 5장). 변형 한 편의 목록(JSON)을 판정한다.

    worker/.venv/bin/python -m harness.checks.variant_check <variant.json> [--json OUT] [--threshold 이름=값]

목록(경로는 목록 파일 기준, 상자는 화면 비율 [x, y, w, h]):
    {"product": {"image": "product.png", "box": [0.2, 0.1, 0.6, 0.8]},  # 기준 제품 사진. box를 빼면 사진 전체
     "shots": [{"image": "shot-1.png", "box": [...]}],                 # 제품이 나오는 샷 화면과 그 안의 제품 영역
     "video": "variant.mp4",                                          # 얼굴을 볼 완성 영상
     "characters": ["face.png"],                                      # 캐릭터 기준 얼굴(없으면 사람이 나오면 안 된다)
     "character_spans": [[0.0, 4.5]]}                                 # 캐릭터가 나와야 하는 구간(초). 빼면 영상 전체

- product_fidelity: 샷 제품 영역과 기준 제품 영역의 DINOv2 CLS 코사인이 product_tau 이상인 샷 비율(기준 0.90).
  product_tau는 보정 세트의 동일 오류율 지점(docs/review-verification/commerce-ax.md 2C)
- face_consistency: 캐릭터 구간 표본 프레임(초당 5장) 가운데 또렷한 얼굴 하나가 캐릭터 기준 얼굴과 SFace 코사인
  0.363(worker/faces/tracks.py 같은 사람 기준) 이상인 프레임 비율(기준 0.90). 캐릭터가 없으면 재지 않는다
- unknown_faces: 어느 캐릭터와도 0.363 미만인 또렷한 얼굴이 나온 표본 프레임 수(기준 0). 작거나 가장자리에 걸린
  얼굴(faces.tracks.is_clear가 아닌 얼굴)은 판정하지 못해 세지 않는다
- clip_i(기록만): 같은 영역의 SigLIP 이미지 코사인. CLIP 가중치는 모델 카드가 배포 용도를 범위 밖으로 적어 쓰지 않는다

DINOv2·SigLIP은 torch가 있는 devlog/imagegen/.venv에서 CPU로 돈다(이 파일을 --embed로 다시 부른다). 얼굴은
worker/.venv의 YuNet·SFace(faces.models, cv2 CPU)로 본다. GPU 잠금 밖에서 돌도록 GPU를 숨긴다(CUDA_VISIBLE_DEVICES).
보정 세트에서 DINOv2는 모양이 같고 색만 다른 제품을 가르지 못했다(같은 기록 2C). 색 바뀜은 이 검사로 잡히지 않는다.
"""

import argparse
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
              "face_sim": SPLIT_SIM}
AT_MOST = {"unknown_faces"}  # 값이 기준 이하여야 통과
METRICS = ("product_fidelity", "face_consistency", "unknown_faces")
CROP = 224
MODELS = {"dino": ("facebook/dinov2-base", "f9e44c814b77203eaa57a6bdbbd535f21ede1415"),
          "clip_i": ("google/siglip-base-patch16-224", "7fd15f0689c79d79e38b1c2e2e2370a7bf2761ed")}
EMBED_PYTHON = ROOT / "devlog" / "imagegen" / ".venv" / "bin" / "python"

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


def product_scores(manifest: dict, base: Path, image_embed: ImageEmbed, tau: float) -> tuple[list[dict], float]:
    ref = manifest["product"]
    crops = [square_crop(Image.open(base / ref["image"]), ref.get("box"))]
    crops += [square_crop(Image.open(base / s["image"]), s["box"]) for s in manifest["shots"]]
    emb = image_embed(crops)
    shots = []
    for n, s in enumerate(manifest["shots"], 1):
        dino = float(emb["dino"][0] @ emb["dino"][n])
        shots.append({"image": s["image"], "dino": round(dino, 4), "clip_i": round(float(emb["clip_i"][0] @ emb["clip_i"][n]), 4),
                      "passed": dino >= tau})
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
          frames: Frames = video_frames) -> dict:
    """faces는 (detect, embed). 빼면 faces.models.load_models()로 YuNet·SFace를 올린다."""
    t = THRESHOLDS | thresholds
    manifest = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    problems = {}
    shots, fidelity = product_scores(manifest, base, image_embed, t["product_tau"])
    if not shots:
        problems["product"] = ["제품 샷 없음"]
    elif low := [f"{s['image']}: DINOv2 {s['dino']}" for s in shots if not s["passed"]]:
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
