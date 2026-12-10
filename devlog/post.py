"""매일 19:00: 전후 비교 릴스와 어제 만든 개발 일지를 번갈아 올린다. python -m devlog.post [--date YYYY-MM-DD]

차례는 posts.json의 마지막 기록으로 정한다. 차례인 쪽이 없거나 실패하면 다른 쪽을 올리고, 둘 다 없으면 아무것도 하지 않는다.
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
    if (folder / "publishing.json").exists():
        print(f"개발 일지 {folder.name}: 사람 확인 필요(publishing.json)", file=sys.stderr)
        return None
    if (folder / "devlog.mp4").exists() and not (folder / "published.json").exists():
        return folder, "devlog.mp4"
    return None


def _move_to_posted(folder: Path, day: date) -> None:
    """게시한 대기열 항목의 published.json에 출처를 먼저 적고 beforeafter/<날짜>/로 옮긴다."""
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    marker = folder / "published.json"
    rec = json.loads(marker.read_text(encoding="utf-8"))
    rec.update(date=day.isoformat(), source=meta["source"], short_id=meta["short_id"])
    marker.write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    dest = _dest(folder.parents[1], day)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))


def _marker(path: Path) -> dict:
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return rec if isinstance(rec, dict) else {}


def _is_day(name: str) -> bool:
    try:
        date.fromisoformat(name)
    except ValueError:
        return False
    return True


def _post_day(marker: Path) -> str | None:
    """게시 날짜: 읽히는 at이 있으면 한국 시간 날짜, 없으면(손으로 올린 표시) date 값, 그다음 날짜 폴더 이름."""
    rec = _marker(marker)
    try:
        return datetime.fromisoformat(rec["at"]).astimezone(KST).date().isoformat()
    except (KeyError, TypeError, ValueError):
        pass
    if isinstance(rec.get("date"), str) and _is_day(rec["date"]):
        return rec["date"]
    return marker.parent.name if _is_day(marker.parent.name) else None


def _posted_today(base: Path, today: date, records: list[dict]) -> bool:
    """posts.json이나 개발 일지·전후 비교·대기열 폴더의 published.json·publishing.json에 오늘 게시가 있는지.

    손으로 올린 표시와 결과를 모르는 게시(publishing.json)도 오늘 게시로 센다.
    """
    if any(r["date"] == today.isoformat() for r in records):
        return True
    markers = []
    for name in ("published.json", "publishing.json"):
        markers += [m for m in base.glob(f"*/{name}") if _is_day(m.parent.name)]
        markers += list((base / reelqueue.QUEUE).glob(f"*/{name}"))
    markers += list((base / reelqueue.POSTED).glob("*/published.json"))
    return any(_post_day(m) == today.isoformat() for m in markers)


def _dest(base: Path, day: date) -> Path:
    return base / reelqueue.POSTED / day.isoformat()


def _recover(base: Path, records: list[dict]) -> list[dict]:
    """올라갔는데 대기열에 남은 항목(published.json에 media_id)을 기록하고 옮겨 마무리한다."""
    for folder in reelqueue.held(base):
        rec = _marker(folder / "published.json")
        if not rec.get("media_id") or not rec.get("at") or reelqueue.read_meta(folder) is None:
            continue
        day = datetime.fromisoformat(rec["at"]).astimezone(KST).date()
        if _dest(base, day).exists():
            raise FileExistsError(f"{_dest(base, day)} 이미 있다")
        if not any(r["media_id"] == rec["media_id"] for r in records):
            source = json.loads((folder / "meta.json").read_text(encoding="utf-8"))["source"]
            records = records + [{"date": day.isoformat(), "kind": "beforeafter", "media_id": rec["media_id"],
                                  "source": source}]
            _write(base, records)
        _move_to_posted(folder, day)
    return records


def run(today: date, base: Path, send: Callable[[Path, str], str | None] = _send) -> int:
    try:
        records = _recover(base, _read(base))
    except FileExistsError as e:
        print(f"게시 실패: {e}", file=sys.stderr)
        return 1
    for folder in reelqueue.held(base):
        print(f"대기열 항목 {folder.name}: 사람 확인 필요", file=sys.stderr)
    if _posted_today(base, today, records):
        print(f"{today} 이미 게시함")
        return 0
    last = records[-1] if records else {}
    last_source = next((r["source"] for r in reversed(records) if r["kind"] == "beforeafter"), None)
    failed = False
    for kind in next_kinds(last.get("kind")):
        found = _find(kind, today, base, last_source)
        if not found:
            continue
        folder, video = found
        if kind == "beforeafter" and _dest(base, today).exists():
            print(f"게시 실패: {_dest(base, today)} 이미 있다", file=sys.stderr)
            failed = True
            continue
        try:
            media_id = send(folder, video)
        except (PublishError, httpx.HTTPError) as e:
            print(f"게시 실패: {e}", file=sys.stderr)
            if (folder / "publishing.json").exists():  # 올라갔을 수 있다. 다른 종류까지 올리면 하루 두 편이 된다
                print(f"{folder.name}: 게시 결과를 알 수 없다, 사람 확인 필요", file=sys.stderr)
                return 1
            failed = True
            if kind == "beforeafter" and reelqueue.fail(folder):
                print(f"대기열 항목 {folder.name}: {reelqueue.MAX_FAILURES}번 실패해 failed로 옮김", file=sys.stderr)
            continue
        if media_id is None:  # 이미 올라간 폴더. 기록 없이 다음 종류로
            print(f"{folder.name} 이미 게시됨")
            continue
        source = reelqueue.read_meta(folder)["source"] if kind == "beforeafter" else None
        _write(base, records + [{"date": today.isoformat(), "kind": kind, "media_id": media_id, "source": source}])
        if kind == "beforeafter":
            _move_to_posted(folder, today)
        print(f"{today} 게시함({kind}): {media_id}")
        return 0
    if not failed:
        print(f"{today} 올릴 것이 없다")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="전후 비교 릴스와 개발 일지를 번갈아 인스타그램에 게시한다")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(KST).date())
    args = parser.parse_args(argv)
    return run(args.date, ROOT / "devlog" / "out")


if __name__ == "__main__":
    raise SystemExit(main())
