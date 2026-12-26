"""매일 실행: 인사이트를 모으고 오늘(한국 시간) 개발 일지 숏츠를 만들기만 한다. python -m devlog.daily [--date YYYY-MM-DD]

19:00 devlog.post가 이것을 먼저 부르고 바로 올린다. 23:55 실행은 인사이트 모으기와, 19:00 뒤 게시하지 못한 날의 만들기다. 이미 게시한 날(published.json)은 건너뛰고, 커밋이 없는 날은 만들지 않는다.
예약 실행은 devlog/deploy/의 systemd 타이머.
"""

import argparse
import subprocess
import sys
from collections.abc import Callable
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

from devlog import ROOT, hashtags, report
from devlog.make import make as make_video
from devlog.publish import MediaGone, PublishError, check_token, fetch_insights, load_config
from devlog.sources import KST


NOTIFY = ROOT / "scripts" / "notify.sh"


def _notify(title: str, body: str) -> None:
    """scripts/notify.sh로 사람에게 알린다. 스크립트가 없거나 실패해도 조용히 넘어간다."""
    if not NOTIFY.is_file():
        return
    try:
        subprocess.run([str(NOTIFY), title, body], check=False, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"알림 보내기 실패: {e}", file=sys.stderr)


def mark_gone(base: Path, media_id: str) -> None:
    """계정에서 없어진 게시물에 removed_at을 남긴다(posts.json·published.json). 로그는 이때 한 번만."""
    from devlog.unpublish import mark_removed  # unpublish가 post를, post가 이 모듈을 import한다

    mark_removed(base, media_id, datetime.now(timezone.utc).isoformat())
    print(f"없어진 게시물({media_id})을 내림으로 표시했다. 다음부터 부르지 않는다", file=sys.stderr)


def _collect(base: Path, notify: Callable[[str, str], None] = _notify) -> None:
    cfg = load_config()
    with httpx.Client(timeout=60) as client:
        try:
            check_token(cfg, client)
        except (PublishError, httpx.HTTPError) as e:  # 알리기만 하고 인사이트 모으기는 그대로 해 본다
            print(f"경고: 인스타그램 토큰 확인 실패: {e}", file=sys.stderr)
            notify("CutPick 개발 일지: 인스타그램 토큰 확인 실패", f"{e}. devlog/.env의 IG_ACCESS_TOKEN을 확인한다.")

        def fetch(media_id: str) -> dict | None:
            try:
                return fetch_insights(cfg, client, media_id)
            except MediaGone:  # 계정에 없는 게시물은 내린 것으로 남겨 다음부터 부르지 않는다
                mark_gone(base, media_id)
                return None
            except (PublishError, httpx.HTTPError) as e:  # 한 게시물 때문에 나머지를 멈추지 않는다
                print(f"인사이트 건너뜀({media_id}): {e}", file=sys.stderr)
                return None

        now = datetime.now(timezone.utc)
        hashtags.collect(base, fetch, now)
        report.collect_beforeafter(base, fetch, now)
    message = hashtags.rotate(base, datetime.now(KST).date())
    if message:
        print(message)


def _shoot(day: date) -> None:
    from devlog import screens
    screens.refresh(ROOT, day)


def run(day: date, base: Path, make: Callable[[date, Path], object] = make_video,
        collect: Callable[[Path], None] = _collect, shoot: Callable[[date], None] | None = None) -> int:
    try:
        collect(base)
    except Exception as e:  # 인사이트 때문에 만들기를 막지 않는다
        print(f"인사이트 건너뜀: {e}", file=sys.stderr)
    out = base / day.isoformat()
    if (out / "published.json").exists():
        print(f"{day} 이미 게시함")
        return 0
    try:
        (shoot or _shoot)(day)  # 화면 코드가 바뀐 날만 다시 찍어 그날 재료에 넣는다
    except Exception as e:  # 캡처 때문에 일지를 막지 않는다
        print(f"화면 캡처 건너뜀: {e}", file=sys.stderr)
    try:
        make(day, out)
    except SystemExit as e:  # 커밋이 없는 날
        print(e)
        return 0
    print(f"{day} 만들었다: {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="오늘 개발 일지 숏츠를 만든다(게시는 devlog.post)")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    args = parser.parse_args(argv)
    code = run(args.date, ROOT / "devlog" / "out")
    # 12:00 대기열 채우기는 23:55에만 한다(19:00 devlog.post가 부르는 run에 넣으면 게시가 늦어진다)
    from devlog import promoreel  # 무거운 import(음성·렌더)를 게시 경로에 들이지 않는다
    promoreel.top_up(ROOT / "devlog" / "out")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
