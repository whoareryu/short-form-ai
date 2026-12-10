"""전후 비교 릴스 대기열: 쌓기, 고르기, 쓴 짝 세기."""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

QUEUE = "queue"
POSTED = "beforeafter"
_FILES = ("reel.mp4", "caption.txt", "meta.json")


def add(base: Path, source: str, short_id: str, reel: Path, caption: str, meta: dict,
        now: datetime | None = None) -> Path:
    """항목 폴더를 만든다. meta.json은 마지막에 써서 덜 쓴 항목이 안 보이게 한다."""
    folder = base / QUEUE / f"{source}-{short_id}"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reel, folder / "reel.mp4")
    (folder / "caption.txt").write_text(caption, encoding="utf-8")
    made_at = (now or datetime.now(timezone.utc)).isoformat()
    full = {**meta, "source": source, "short_id": short_id, "made_at": made_at}
    (folder / "meta.json").write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    return folder


def _meta(folder: Path) -> dict:
    return json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def items(base: Path) -> list[Path]:
    """세 파일이 모두 있는 항목을 만든 시각 순으로 돌려준다."""
    root = base / QUEUE
    if not root.is_dir():
        return []
    done = [d for d in root.iterdir() if d.is_dir() and all((d / f).exists() for f in _FILES)]
    return sorted(done, key=lambda d: _meta(d)["made_at"])


def pick(base: Path, last_source: str | None) -> Path | None:
    """직전과 다른 source의 첫 항목, 없으면 첫 항목."""
    found = items(base)
    for d in found:
        if _meta(d)["source"] != last_source:
            return d
    return found[0] if found else None


def used(base: Path) -> set[tuple[str, str]]:
    """대기열과 게시 기록에 남은 (source, short_id) 짝."""
    pairs = {(m["source"], m["short_id"]) for m in map(_meta, items(base))}
    for path in (base / POSTED).glob("*/published.json"):
        rec = json.loads(path.read_text(encoding="utf-8"))
        if "source" in rec and "short_id" in rec:
            pairs.add((rec["source"], rec["short_id"]))
    return pairs


def source_count(base: Path, source: str) -> int:
    return sum(1 for s, _ in used(base) if s == source)
