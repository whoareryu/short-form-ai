"""매일 19:00: 전후 비교 릴스와 어제 만든 개발 일지를 번갈아 올린다. python -m devlog.post [--date YYYY-MM-DD]

차례는 posts.json의 마지막 기록으로 정한다. 차례인 쪽이 없으면 다른 쪽을 올리고, 둘 다 없으면 아무것도 하지 않는다.
"""

import argparse
import json
import shutil
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from devlog import ROOT, reelqueue
from devlog.publish import PublishError, load_config, publish
from devlog.sources import KST

POSTS = "posts.json"


def _send(folder: Path, video: str) -> str | None:
    with httpx.Client(timeout=120) as client:
        return publish(folder, load_config(), client, video=video)


def next_kinds(last: str | None) -> list[str]:
    """직전 종류의 반대가 먼저."""
    return ["devlog", "beforeafter"] if last == "beforeafter" else ["beforeafter", "devlog"]


def _read(base: Path) -> list[dict]:
    path = base / POSTS
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _write(base: Path, records: list[dict]) -> None:
    (base / POSTS).write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _find(kind: str, today: date, base: Path, last_source: str | None) -> tuple[Path, str] | None:
    if kind == "beforeafter":
        folder = reelqueue.pick(base, last_source)
        return (folder, "reel.mp4") if folder else None
    folder = base / (today - timedelta(days=1)).isoformat()
    if (folder / "devlog.mp4").exists() and not (folder / "published.json").exists():
        return folder, "devlog.mp4"
    return None


def _move_to_posted(folder: Path, today: date) -> dict:
    """게시한 대기열 항목을 beforeafter/<오늘>/로 옮기고 published.json에 출처를 더한다."""
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    dest = folder.parents[1] / reelqueue.POSTED / today.isoformat()
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))
    marker = dest / "published.json"
    rec = json.loads(marker.read_text(encoding="utf-8"))
    rec.update(date=today.isoformat(), source=meta["source"], short_id=meta["short_id"])
    marker.write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def run(today: date, base: Path, send: Callable[[Path, str], str | None] = _send) -> int:
    records = _read(base)
    if any(r["date"] == today.isoformat() for r in records):
        print(f"{today} 이미 게시함")
        return 0
    last = records[-1] if records else {}
    last_source = next((r["source"] for r in reversed(records) if r["kind"] == "beforeafter"), None)
    for kind in next_kinds(last.get("kind")):
        found = _find(kind, today, base, last_source)
        if found:
            break
    else:
        print(f"{today} 올릴 것이 없다")
        return 0
    folder, video = found
    try:
        media_id = send(folder, video)
    except (PublishError, httpx.HTTPError) as e:
        print(f"게시 실패: {e}", file=sys.stderr)
        return 1
    if media_id is None:  # 이미 올라간 폴더. 기록은 남기지 않는다
        print(f"{folder.name} 이미 게시됨")
        return 0
    source = _move_to_posted(folder, today)["source"] if kind == "beforeafter" else None
    _write(base, records + [{"date": today.isoformat(), "kind": kind, "media_id": media_id, "source": source}])
    print(f"{today} 게시함({kind}): {media_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="전후 비교 릴스와 개발 일지를 번갈아 인스타그램에 게시한다")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    args = parser.parse_args(argv)
    return run(args.date, ROOT / "devlog" / "out")


if __name__ == "__main__":
    raise SystemExit(main())
