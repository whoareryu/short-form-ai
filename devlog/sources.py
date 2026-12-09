"""재료 모으기: 그날(한국 시간)의 커밋, 개발 N일차, 허용 폴더에서 그날 바뀐 이미지, 그날 만든 숏츠의 프레임."""

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image

from devlog.privacy import inside, redact

KST = ZoneInfo("Asia/Seoul")
FIRST_DAY = date(2026, 12, 1)  # 첫 커밋 날이 1일차
# 테스트 데이터로 만든 캡처·결과 프레임만 쓴다. 이 밖의 이미지는 보지 않는다.
IMAGE_DIRS = ("worker/out/screens", "worker/out/faces")
SHORTS_DIR = "worker/out"  # 그 아래 */shorts/*.mp4
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
MIN_IMAGE_SIDE = 720  # 긴 변이 이보다 작은 이미지(얼굴 썸네일, 축소 프레임)는 화면에 키우면 뭉개진다
MAX_CAPTURES = 24
MAX_SHORTS = 8

Runner = subprocess.run


@dataclass
class Commit:
    sha: str
    time: str  # "HH:MM", 한국 시간
    subject: str
    files: int
    tests: int  # 바뀐 테스트 파일 수


@dataclass
class Picture:
    id: str
    path: Path
    label: str  # 모델에게 보여 줄 설명(저장소 기준 경로, 숏츠는 훅 제목)
    size: tuple[int, int]


@dataclass
class Materials:
    day: date
    day_number: int
    commits: list[Commit]
    pictures: list[Picture]
    warnings: list[str] = field(default_factory=list)


def day_number(day: date) -> int:
    return (day - FIRST_DAY).days + 1


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(), KST)
    return start, start + timedelta(days=1)


def _is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return "/tests/" in f"/{path}" or name.startswith("test_") or ".test." in name or ".spec." in name


def commits(root: Path, day: date, warnings: list[str], run=Runner) -> list[Commit]:
    """그날 커밋을 시간 순으로. 제목에서 비밀처럼 보이는 문자열은 빼고 warnings에 적는다."""
    start, end = _bounds(day)
    cmd = ["git", "-C", str(root), "log", "--reverse", f"--since={start.isoformat()}", f"--until={end.isoformat()}",
           "--date=format-local:%H:%M", "--format=%x1e%h%x1f%ad%x1f%s", "--numstat"]
    out = run(cmd, check=True, capture_output=True, text=True, env={**os.environ, "TZ": "Asia/Seoul"}).stdout
    result = []
    for block in out.split("\x1e")[1:]:
        head, *rest = block.strip("\n").split("\n")
        sha, hhmm, subject = head.split("\x1f", 2)
        paths = [line.split("\t")[-1] for line in rest if line.count("\t") >= 2]
        subject, found = redact(subject)
        if found:
            warnings.append(f"커밋 {sha} 제목에서 비밀처럼 보이는 문자열 {len(found)}개를 뺐다")
        result.append(Commit(sha, hhmm, subject, len(paths), sum(map(_is_test, paths))))
    return result


def _on_day(path: Path, day: date) -> bool:
    start, end = _bounds(day)
    return start.timestamp() <= path.stat().st_mtime < end.timestamp()


def _family(p: Path) -> tuple[Path, str]:
    """이름 첫 마디(숫자 뺌)가 같은 이미지는 한 무리다: endcard-dark-wide-422와 endcard-light-375-collapsed."""
    return p.parent, re.sub(r"\d+", "", p.stem.split("-")[0])


def captures(root: Path, day: date) -> list[Path]:
    """허용 폴더에서 그날 바뀐 이미지. 작은 이미지는 빼고, 비슷한 이름은 가장 먼저 만든 하나만. 오래된 것부터."""
    roots = [root / d for d in IMAGE_DIRS]
    found = []
    for base in roots:
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.suffix.lower() in IMAGE_SUFFIXES and p.is_file() and inside(p, roots) and _on_day(p, day):
                with Image.open(p) as im:
                    w, h = im.size
                    if max(w, h) >= MIN_IMAGE_SIDE and w <= 2 * h:  # 아주 넓은 이미지(모음표)는 너무 작게 보인다
                        found.append(p)
    found.sort(key=lambda p: (p.stat().st_mtime, str(p)))
    seen, kept = set(), []
    for p in found:
        if _family(p) not in seen:
            seen.add(_family(p))
            kept.append(p)
    return kept[:MAX_CAPTURES]


def clips(root: Path, day: date) -> list[Path]:
    """허용 폴더에서 그날 만든 확인용 영상(얼굴 흐림 확인 등). 비슷한 이름은 하나만."""
    roots = [root / d for d in IMAGE_DIRS]
    found = sorted((p for base in roots if base.is_dir() for p in base.rglob("*.mp4")
                    if p.is_file() and inside(p, roots) and _on_day(p, day)), key=lambda p: (p.stat().st_mtime, str(p)))
    seen, kept = set(), []
    for p in found:
        if _family(p) not in seen:
            seen.add(_family(p))
            kept.append(p)
    return kept[:MAX_SHORTS]


def shorts(root: Path, day: date) -> list[Path]:
    """그날 만든 숏츠 영상. 원본 영상(폴더 이름)마다 가장 최근에 만든 결과의 첫 편 하나만(장면이 겹치지 않게)."""
    base = root / SHORTS_DIR
    if not base.is_dir():
        return []
    videos = [p for p in base.glob("**/shorts/*.mp4")
              if "artifacts" not in p.parts and inside(p, [base]) and _on_day(p, day)]
    latest: dict[str, tuple[float, Path]] = {}  # 원본 영상 이름 → (만든 시각, 결과 폴더)
    for p in videos:
        made = (p.stat().st_mtime, p.parent.parent)
        latest[made[1].name] = max(latest.get(made[1].name, made), made)
    firsts = [min(p for p in videos if p.parent.parent == folder) for _, folder in latest.values()]
    return sorted(firsts)[:MAX_SHORTS]


def short_title(video: Path) -> str:
    """숏츠 옆 EDL의 훅 제목. 없으면 빈 글."""
    edl = video.parent.parent / "artifacts" / "edl" / f"{video.stem}.json"
    try:
        return str(json.loads(edl.read_text(encoding="utf-8")).get("hook_title") or "")
    except (OSError, ValueError):
        return ""


def short_frame(video: Path, dest: Path, run=Runner) -> Path:
    """숏츠 중간쯤(40%) 프레임 한 장."""
    dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                    check=True, capture_output=True, text=True).stdout.strip() or 0)
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{dur * 0.4:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "2",
         str(dest)], check=True, capture_output=True)
    return dest


def gather(root: Path, day: date, work: Path, run=Runner) -> Materials:
    """재료를 모은다. 숏츠 프레임은 work 폴더에 뽑는다."""
    warnings: list[str] = []
    found = commits(root, day, warnings, run)
    pictures = []
    for p in captures(root, day):
        with Image.open(p) as im:
            pictures.append(Picture(f"i{len(pictures) + 1}", p, str(p.relative_to(root)), im.size))
    work.mkdir(parents=True, exist_ok=True)
    for v in clips(root, day):
        frame = short_frame(v, work / f"clip-{len(pictures) + 1}.jpg", run)
        with Image.open(frame) as im:
            pictures.append(Picture(f"i{len(pictures) + 1}", frame, f"확인용 영상 프레임({v.relative_to(root)})",
                                    im.size))
    for v in shorts(root, day):
        frame = short_frame(v, work / f"short-{len(pictures) + 1}.jpg", run)
        title, hidden = redact(short_title(v))
        if hidden:
            warnings.append(f"{v.name} 훅 제목에서 비밀처럼 보이는 문자열을 뺐다")
        label = f"만든 숏츠 프레임({v.relative_to(root)})" + (f", 훅 제목: {title}" if title else "")
        with Image.open(frame) as im:
            pictures.append(Picture(f"i{len(pictures) + 1}", frame, label, im.size))
    return Materials(day, day_number(day), found, pictures, warnings)
