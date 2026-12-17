"""우리 화면 자동 캡처: 화면 코드가 바뀐 날 가짜 데이터로 화면을 찍고, 그림이 달라진 것만 재료 폴더에 둔다.

재료 폴더(sources.IMAGE_DIRS)는 그날 바뀐 이미지만 고르므로, 달라진 화면만 그날 일지에 들어간다.
찍기는 별도 venv(devlog/capture/.venv, Playwright)에서 돈다. 설계: docs/design/devlog-visuals.md
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from devlog import ROOT
from devlog.capture.shoot import SCENES
from devlog.sources import KST, _bounds, _on_day
from render.overlays import _font

OUT = "worker/out/screens/auto"  # sources.IMAGE_DIRS 아래
CAPTURE_PY = ROOT / "devlog" / "capture" / ".venv" / "bin" / "python"
SHOOT = ROOT / "devlog" / "capture" / "shoot.py"
API_BASE = "http://api.capture.test"  # shoot.API와 같다
PORT = 3917
SAME_SHARE = 0.00005  # 바뀐 픽셀이 이 비율(780x1688에서 약 66픽셀) 미만이면 같은 화면. 같은 화면을 두 번 찍으면 0픽셀 차이였다(2026-12-14)


def frontend_changed(root: Path, day: date, run=subprocess.run) -> bool:
    """그날(한국 시간) frontend/를 바꾼 커밋이 있는가."""
    start, end = _bounds(day)
    out = run(["git", "-C", str(root), "log", "--format=%H", f"--since={start.isoformat()}",
               f"--until={end.isoformat()}", "--", "frontend/"], capture_output=True, text=True, check=True).stdout
    return bool(out.strip())


def same(a: Path, b: Path) -> bool:
    with Image.open(a) as x, Image.open(b) as y:
        if x.size != y.size:
            return False
        diff = ImageChops.difference(x.convert("RGB"), y.convert("RGB")).convert("L").point(lambda v: 255 if v > 16 else 0)
        return diff.histogram()[255] < SAME_SHARE * x.size[0] * x.size[1]


def keep_changed(new: list[Path], dest: Path) -> list[Path]:
    """새로 찍은 그림 중 처음이거나 달라진 것만 dest에 옮긴다(옮긴 파일의 수정 시각이 오늘이 된다)."""
    dest.mkdir(parents=True, exist_ok=True)
    kept = []
    for p in new:
        target = dest / p.name
        if target.exists() and same(p, target):
            continue
        shutil.copyfile(p, target)
        kept.append(target)
    return kept


def _still(path: Path, size: tuple[int, int], top: str, bottom: str, label: str, y: float = 0.5) -> None:
    """사람·실제 영상 없이 만든 예시 그림(그라데이션과 글자)."""
    w, h = size
    im = Image.new("RGB", size)
    d = ImageDraw.Draw(im)
    a, b = tuple(int(top[i:i + 2], 16) for i in (1, 3, 5)), tuple(int(bottom[i:i + 2], 16) for i in (1, 3, 5))
    for row in range(h):
        t = row / (h - 1)
        d.line([(0, row), (w, row)], fill=tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    f = _font(max(24, min(w, h) // 9))
    d.text((w / 2, h * y), label, font=f, fill="white", anchor="mm")
    im.save(path)


def media(folder: Path, run=subprocess.run) -> Path:
    """화면에 들어갈 예시 원본(가로, 2분: 자막·숏폼 시간이 그 안에 있다), 숏폼 3개(세로), 인물 자리 그림 3개."""
    folder.mkdir(parents=True, exist_ok=True)
    clips = {"source": ((960, 540), "#3a2a1e", "#c98b4f", "예시 원본 영상")}
    colors = [("#2b3a4a", "#d9a066"), ("#40263a", "#e6b37a"), ("#1f3b2f", "#c9d18a")]
    for i, (top, bottom) in enumerate(colors, 1):
        clips[f"short-{i}"] = ((540, 960), top, bottom, f"숏폼 {i}")
        _still(folder / f"person-{i}.png", (240, 240), top, bottom, f"인물 {i}")
    for name, (size, top, bottom, label) in clips.items():
        still = folder / f"{name}.png"
        _still(still, size, top, bottom, label, y=0.28)  # 가운데는 자막·재생 버튼 자리
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(still), "-t", "120", "-r", "1",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(folder / f"{name}.mp4")], check=True)
    return folder


def _copy(frontend: Path, dest: Path) -> Path:
    """.env 파일(재료 단계는 읽지 않는다)과 빌드 결과·의존성 없이 화면 코드를 복사한다."""
    shutil.copytree(frontend, dest, ignore=shutil.ignore_patterns("node_modules", ".next", ".env*"))
    return dest


def _serve(frontend: Path, run, popen) -> subprocess.Popen:
    """frontend는 _copy한 폴더. 의존성을 깔고 빌드해 띄운다."""
    env = {**os.environ, "NEXT_PUBLIC_API_BASE": API_BASE, "NEXT_TELEMETRY_DISABLED": "1"}
    run(["npm", "ci", "--no-audit", "--no-fund"], cwd=frontend, check=True, env=env, capture_output=True)
    run(["npx", "next", "build"], cwd=frontend, check=True, env=env, capture_output=True)
    server = popen(["npx", "next", "start", "-p", str(PORT), "-H", "127.0.0.1"], cwd=frontend, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/login", timeout=2)
            return server
        except OSError:
            time.sleep(1)
    _stop(server)
    raise RuntimeError("화면 서버가 뜨지 않았다")


def _stop(server: subprocess.Popen) -> None:
    """npx 아래 실제 서버(node)까지 묶음째 끈다."""
    try:
        os.killpg(server.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    server.wait(timeout=30)


def drop_failed(stderr: str, dest: Path, day: date) -> list[Path]:
    """찍기 도구가 실패로 남긴 화면("캡처 실패 <이름>: <까닭>")을 로그로 옮기고, 그날 앞서 찍혀 재료 폴더에 있는 같은
    이름 그림을 지운다(깨진 화면이 그날 일지에 쓰이느니 카드로 만든다). 지운 파일 목록."""
    removed = []
    names = {scene[0] for scene in SCENES}
    for line in stderr.splitlines():
        if line.startswith("캡처 경고"):
            print(line, file=sys.stderr)
        if not line.startswith("캡처 실패"):
            continue
        print(line, file=sys.stderr)
        name = line.removeprefix("캡처 실패").split(":", 1)[0].strip()
        if name not in names or Path(name).name != name:  # 찍기 도구가 아는 화면 이름만(경로가 섞인 이름은 지우지 않는다)
            print(f"모르는 화면 이름이라 지우지 않는다: {name!r}", file=sys.stderr)
            continue
        old = dest / f"{name}.png"
        if old.is_file() and _on_day(old, day):
            old.unlink()
            removed.append(old)
            print(f"그날 앞서 찍은 {old.name}을 지웠다(이번 캡처가 실패해서)", file=sys.stderr)
    return removed


def capture(root: Path, run=subprocess.run, popen=subprocess.Popen, day: date | None = None) -> list[Path]:
    """화면을 빌드해 띄우고 찍은 뒤, 달라진 그림만 재료 폴더에 둔다. 오류·빈 화면은 찍기 도구가 빼고 표준 오류에
남긴 까닭을 로그로 옮긴다(모두 빠지면 그날 일지는 카드로 만든다)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        media(tmp / "media", run)
        server = _serve(_copy(root / "frontend", tmp / "frontend"), run, popen)
        try:
            done = run([str(CAPTURE_PY), str(SHOOT), f"http://127.0.0.1:{PORT}", str(tmp / "media"), str(tmp / "shots")],
                       capture_output=True, text=True, check=True)
        finally:
            _stop(server)
        # 오류·빈 화면은 찍지 않았다(shoot.broken). 어떤 화면이 왜인지 남기고 그날 앞서 찍힌 같은 화면도 지운다
        drop_failed(done.stderr or "", root / OUT, day or datetime.now(KST).date())
        return keep_changed([Path(line) for line in done.stdout.split()], root / OUT)


def refresh(root: Path, day: date, run=subprocess.run, popen=subprocess.Popen) -> list[Path]:
    """화면 코드가 바뀐 날만 다시 찍는다. 찍을 도구가 없으면 건너뛴다."""
    if not frontend_changed(root, day, run):
        return []
    if not CAPTURE_PY.exists():
        print("화면 캡처 건너뜀: devlog/capture/.venv 없음")
        return []
    kept = capture(root, run, popen, day)
    print(f"화면 캡처: 바뀐 화면 {len(kept)}장" + "".join(f"\n  {p.name}" for p in kept))
    return kept


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="화면 코드가 바뀐 날 우리 화면을 다시 찍는다")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    parser.add_argument("--force", action="store_true", help="화면 코드가 바뀌지 않은 날에도 찍는다")
    args = parser.parse_args(argv)
    if args.force:
        print("\n".join(str(p) for p in capture(ROOT, day=args.date)))
    else:
        refresh(ROOT, args.date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
