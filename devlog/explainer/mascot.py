"""CutPick 마스코트 시안 그리기(정지 이미지 1080×1350, 시안마다 정면·3/4).

    worker/.venv/bin/python -m devlog.explainer.mascot --out DIR [--concepts A B C] [--samples 64]

블렌더(`mascot_scene.py`)가 투명 배경으로 그린 캐릭터를 카드와 같은 슬레이트 바탕에 얹는다.
결과: <시안>.png(정면), <시안>-34.png(3/4), <시안>.txt(한 줄 설명).
"""

import argparse
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from devlog.explainer import blender, compose

SCRIPT = Path(__file__).with_name("mascot_scene.py")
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


def render(concept: str, view: str, dest: Path, samples: int) -> Path:
    exe = blender.find_blender()
    if exe is None:
        raise blender.BlenderMissing("블렌더를 찾지 못했다(CUTPICK_BLENDER 또는 ~/opt/blender/blender)")
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.png"
        done = subprocess.run([str(exe), "-b", "--factory-startup", "-P", str(SCRIPT), "--", concept, view, str(raw),
                               str(samples)], capture_output=True, text=True)
        if done.returncode != 0 or not raw.is_file():
            raise RuntimeError(f"블렌더 렌더 실패: {(done.stdout + done.stderr)[-800:]}")
        fg = Image.open(raw).convert("RGBA")
        im = backdrop(fg.size).convert("RGBA")
        im.alpha_composite(fg)
        im.convert("RGB").save(dest)
    return dest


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
