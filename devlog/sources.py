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

from devlog.privacy import blur_faces, inside, redact

KST = ZoneInfo("Asia/Seoul")
FIRST_DAY = date(2026, 12, 1)  # 첫 커밋 날이 1일차
# 우리 화면 캡처만 쓴다. 남의 영상 속 얼굴이 담긴 확인 결과(worker/out/faces)는 게시물에 넣지 않는다.
# screens/ 바로 아래 수동 캡처(실제 계정·작업 화면일 수 있다)는 빼고, 자동 캡처(가짜 데이터)와
# 사람이 공개해도 된다고 옮긴 것만 본다.
IMAGE_DIRS = ("worker/out/screens/auto", "worker/out/screens/public")
SHORTS_DIR = "worker/out"  # 그 아래 <원본 이름>/shorts/*.mp4
# 숏츠 프레임은 사람이 나오지 않는 CC BY 원본에서 만든 것만 쓴다(초상권은 CC가 허락하지 않는다).
# 원본 이름 → 출처 표기(작가, 제목 · 주소 · 라이선스와 버전, YouTube CC는 CC BY 3.0). 새 원본은 라이선스를 확인하고
# 여기 적는다. 개발 일지는 캡션에, 전후 비교는 영상 끝 마무리 카드에(beforeafter.end_credit) 넣는다.
SOURCE_CREDITS = {
    "silent-camping": "Andrei Lazăr, Silent Camping & Sunrise Hike · youtu.be/W59wcBSNHRU · CC BY 3.0",
    "silent-barcelona": "Alex Ray, BARCELONA - Fujifilm X-T50 · youtu.be/ploYMRDX3Ns · CC BY 3.0",
    "ba-wicklow-mountains": "LuciannFilm, Free to use 4k drone footage | Wicklow Mountains, Ireland · youtu.be/PrltbUtix4g · CC BY 3.0",
    "ba-flowers-macro": "Not in Potato Quality(Efrain Lopez), 4K - Macro with flowers · youtu.be/FXhnu4kzgI0 · CC BY 3.0",
    "ba-namsan-timelapse": "Harris Kim, 4k south korea – seoul nam mountain timelapse · youtu.be/5DpptRE9G_A · CC BY 3.0",
}
# 원본 이름 → 화면에 제작자 워터마크가 보이는지(사람이 원본을 고르게 훑어 보고 적는다, 2026-12-17). 여기 없는 원본은
# 확인하지 않은 것으로 보고 쓰지 않는다(fail closed). 워터마크가 보이는 원본은 가리지 않고 쓰지 않는다
WATERMARK = {
    "silent-camping": False,  # 12장 고르게 뽑아 봄: 영어 자막은 박혀 있지만 제작자 표시 없음
    "silent-barcelona": False,  # 12장 고르게 뽑아 봄
    "ba-wicklow-mountains": False,  # 앞 14초 제목·263초 뒤 크레딧은 beforeafter.CLEAN으로 피한다
    "ba-flowers-macro": True,  # 제작자 이름이 영상 내내 자리를 바꿔 나온다
    "ba-namsan-timelapse": False,  # 5초마다 64장과 앞 3초·끝 4초를 봄(2026-12-18): 글자·사람 없음, 0:57~2:47 왼쪽 빛번짐
    # 남산: 4K(3840x2026)로 다시 받아 20초마다 16장 봄(2026-12-19): 같음
}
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
    credit: str | None = None  # 남의 영상에서 나온 그림이면 캡션 출처 줄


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


def watermark_free(name: str) -> bool:
    """워터마크가 없다고 확인한 원본만 True(확인 기록이 없거나 보이면 False)."""
    return WATERMARK.get(name) is False


def shorts(root: Path, day: date) -> list[Path]:
    """그날 만든 숏츠 영상. 출처 목록에 있고 워터마크가 없다고 확인한 원본(폴더 이름)마다 가장 최근에 만든 결과의 첫 편 하나만."""
    base = root / SHORTS_DIR
    if not base.is_dir():
        return []
    videos = [p for p in base.glob("**/shorts/*.mp4")
              if "artifacts" not in p.parts and p.parent.parent.name in SOURCE_CREDITS
              and watermark_free(p.parent.parent.name)
              and inside(p, [base]) and _on_day(p, day)]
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
    for v in shorts(root, day):
        frame = short_frame(v, work / f"short-{len(pictures) + 1}.jpg", run)
        if blur_faces(frame) is None:  # 사람이 없는 원본만 쓰지만 지나가는 얼굴까지 흐린다. 검출기가 없으면 쓰지 않는다
            warnings.append(f"얼굴 검출기가 없어 {v.relative_to(root)} 프레임을 뺐다")
            continue
        title, hidden = redact(short_title(v))
        if hidden:
            warnings.append(f"{v.name} 훅 제목에서 비밀처럼 보이는 문자열을 뺐다")
        label = f"만든 숏츠 프레임({v.relative_to(root)})" + (f", 훅 제목: {title}" if title else "")
        with Image.open(frame) as im:
            pictures.append(Picture(f"i{len(pictures) + 1}", frame, label, im.size,
                                    credit=SOURCE_CREDITS[v.parent.parent.name]))
    return Materials(day, day_number(day), found, pictures, warnings)
