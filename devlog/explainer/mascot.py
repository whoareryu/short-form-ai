"""CutPick 마스코트 시안 그리기(정지 이미지 1080×1350, 시안마다 정면·3/4).

    worker/.venv/bin/python -m devlog.explainer.mascot --out DIR [--concepts A B C] [--samples 64]

블렌더(`mascot_scene.py`)가 투명 배경으로 그린 캐릭터를 카드와 같은 슬레이트 바탕에 얹는다.
결과: <시안>.png(정면), <시안>-34.png(3/4), <시안>.txt(한 줄 설명).

릴스·카드 구석에 얹는 싹둑이(A 정면)는 `sprite()`가 투명 배경 RGBA로 준다. 블렌더는 처음 한 번만 돌고
`~/.cache/cutpick-explainer/mascot/`(장면 스크립트·샘플 수 해시)에 둔 것을 다시 쓴다.
"""

import argparse
import hashlib
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from devlog.explainer import blender, compose

SCRIPT = Path(__file__).with_name("mascot_scene.py")
CACHE = Path.home() / ".cache" / "cutpick-explainer" / "mascot"
CHOSEN = "A"  # 싹둑이(사용자 결정 2026-12-18)
SPRITE_SAMPLES = 128
PAD = 36  # 몸 둘레 여백·발밑 그림자 높이(화소, 1080×1350 렌더 기준)
ABOUT = {
    "A": "A 싹둑이: 노란 달걀 몸 위로 벌린 은색 가위 날, 발은 미색 가위 손잡이 고리. '긴 영상에서 잘라 낸다'를 몸으로 보여 줘요.",
    "B": "B 컷이: 잘라 낸 필름 한 칸이 캐릭터가 됐어요. 양옆 구멍 줄과 미색 창 속 얼굴로 '고른 한 장면'을 뜻해요.",
    "C": "C 픽이: 둥근 재생 삼각형 몸이 고른 구간 괄호 [ ]를 들고 있어요. '재생할 구간을 골라 준다'를 뜻해요.",
}


def backdrop(size=(1080, 1350)) -> Image.Image:
    """슬레이트 바탕(위가 조금 밝은 세로 그라데이션)."""
    w, h = size
    top = tuple(min(255, c + 14) for c in compose.BG)
    im = Image.new("RGB", size)
    for y in range(h):
        t = y / (h - 1)
        im.paste(tuple(round(a + (b - a) * t) for a, b in zip(top, compose.BG)), (0, y, w, y + 1))
    return im


def render_raw(concept: str, view: str, dest: Path, samples: int) -> Path:
    """블렌더로 투명 배경 RGBA PNG(1080×1350)를 그린다."""
    exe = blender.find_blender()
    if exe is None:
        raise blender.BlenderMissing("블렌더를 찾지 못했다(CUTPICK_BLENDER 또는 ~/opt/blender/blender)")
    done = subprocess.run([str(exe), "-b", "--factory-startup", "-P", str(SCRIPT), "--", concept, view, str(dest),
                           str(samples)], capture_output=True, text=True)
    if done.returncode != 0 or not dest.is_file():
        raise RuntimeError(f"블렌더 렌더 실패: {(done.stdout + done.stderr)[-800:]}")
    return dest


def render(concept: str, view: str, dest: Path, samples: int) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        fg = Image.open(render_raw(concept, view, Path(tmp) / "raw.png", samples)).convert("RGBA")
        im = backdrop(fg.size).convert("RGBA")
        im.alpha_composite(fg)
        im.convert("RGB").save(dest)
    return dest


def sprite_path(samples: int = SPRITE_SAMPLES, cache: Path = CACHE) -> Path:
    """고른 싹둑이 정면을 몸 둘레로 자르고 그림자는 발밑만 남겨 캐시한다(장면 스크립트가 바뀌면 다시 그린다)."""
    key = hashlib.sha256(SCRIPT.read_bytes() + f"{CHOSEN} front {samples}".encode()).hexdigest()[:16]
    dest = cache / f"{CHOSEN}-front-{key}.png"
    if dest.is_file():
        return dest
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        fg = Image.open(render_raw(CHOSEN, "front", Path(tmp) / "raw.png", samples)).convert("RGBA")
        x0, y0, x1, y1 = fg.getchannel("A").point(lambda v: 255 if v > 200 else 0).getbbox()  # 몸(그림자 빼고)
        box = (max(0, x0 - PAD), max(0, y0 - PAD), min(fg.width, x1 + PAD), min(fg.height, y1 + PAD))
        im = fg.crop(box)
        a = np.asarray(im.getchannel("A")).astype(np.float32)
        yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]].astype(np.float32)
        cx, cy = (x0 + x1) / 2 - box[0], y1 - box[1] - 12  # 발밑
        fall = np.clip(1 - ((xx - cx) / ((x1 - x0) * 0.62)) ** 2 - ((yy - cy) / PAD) ** 2, 0, 1)
        a = np.where(a >= 250, a, a * fall)  # 몸은 그대로, 그림자는 발밑 타원 안에서만 옅게
        im.putalpha(Image.fromarray(a.astype(np.uint8)))
        im.save(dest)
    return dest


@lru_cache(maxsize=8)
def sprite(width: int) -> Image.Image:
    """구석에 얹을 싹둑이(폭 width, RGBA)."""
    im = Image.open(sprite_path()).convert("RGBA")
    return im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="CutPick 마스코트 시안")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--concepts", nargs="+", default=list(ABOUT))
    p.add_argument("--samples", type=int, default=64)
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    for c in a.concepts:
        render(c, "front", a.out / f"{c}.png", a.samples)
        render(c, "34", a.out / f"{c}-34.png", a.samples)
        (a.out / f"{c}.txt").write_text(ABOUT[c] + "\n", encoding="utf-8")
        print(c, "끝")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
