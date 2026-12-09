"""매일 실행: 오늘(한국 시간) 개발 일지 숏츠를 만들고 인스타그램에 게시한다. python -m devlog.daily [--date YYYY-MM-DD]

이미 게시한 날(published.json)은 건너뛰고, 커밋이 없는 날은 만들지도 올리지도 않는다. launchd 예시는 devlog/deploy/.
"""

import argparse
import subprocess
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import httpx

from devlog import ROOT
from devlog.make import make as make_video
from devlog.publish import PublishError, load_config, publish
from devlog.sources import KST


def _post(out: Path) -> str | None:
    with httpx.Client(timeout=120) as client:
        return publish(out, load_config(), client)


def run(day: date, base: Path, make: Callable[[date, Path], object] = make_video,
        post: Callable[[Path], str | None] = _post) -> int:
    out = base / day.isoformat()
    if (out / "published.json").exists():
        print(f"{day} 이미 게시함")
        return 0
    try:
        make(day, out)
    except SystemExit as e:  # 커밋이 없는 날
        print(e)
        return 0
    try:
        media_id = post(out)
    except (PublishError, httpx.HTTPError, subprocess.CalledProcessError) as e:
        print(f"게시 실패: {e}", file=sys.stderr)
        return 1
    print(f"{day} 게시함: {media_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="오늘 개발 일지 숏츠를 만들고 인스타그램에 게시한다")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    args = parser.parse_args(argv)
    return run(args.date, ROOT / "devlog" / "out")


if __name__ == "__main__":
    raise SystemExit(main())
