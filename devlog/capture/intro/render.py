"""CutPick 브랜드 인트로를 만든다. devlog/capture/.venv(Playwright)와 FFmpeg로 돈다.

사용: devlog/capture/.venv/bin/python devlog/capture/intro/render.py <출력 폴더>
intro.html의 draw(t)를 30fps로 한 장씩 그려 PNG로 받고, VP9 webm·H.264 mp4(무음)와 포스터 jpg(마지막 장면)를 만든다.
"""

import base64
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

FPS = 30
NAME = "intro"


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    html = (Path(__file__).parent / "intro.html").resolve().as_uri()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1000, "height": 800})
        page.goto(html)
        page.evaluate("window.ready")
        n = int(page.evaluate("window.DUR") * FPS)
        for i in range(n):
            data = page.evaluate(f"(draw({i / FPS}), document.getElementById('c').toDataURL('image/png'))")
            Path(tmp, f"{i:04d}.png").write_bytes(base64.b64decode(data.split(",", 1)[1]))
        frames = ["-framerate", str(FPS), "-i", f"{tmp}/%04d.png"]
        run = lambda *a: subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)  # noqa: E731
        run(*frames, "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-row-mt", "1", "-pix_fmt", "yuv420p", "-an", str(out / f"{NAME}.webm"))
        run(*frames, "-c:v", "libx264", "-crf", "24", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out / f"{NAME}.mp4"))
        run("-i", f"{tmp}/{n - 1:04d}.png", "-q:v", "4", str(out / f"{NAME}.jpg"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
