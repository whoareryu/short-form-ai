"""전후 비교 릴스 대기열: 쌓기, 고르기, 쓴 짝 세기."""
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

QUEUE = "queue"
POSTED = "beforeafter"
FAILED = "failed"
MAX_FAILURES = 2
_FILES = ("reel.mp4", "caption.txt", "meta.json")
HUMAN_HOLD = "human-review.json"  # codex 통과 + Gemini 불합격: 사람이 볼 때까지 대기열에 보류(devlog.post)
HUMAN_OK = "human-ok.json"  # 사람이 괜찮다고 본 표시: 보류를 지우고 이 파일을 두면 다음 게시에서 Gemini 검토를 건너뛴다
_HOLD = ("published.json", "publishing.json", HUMAN_HOLD)  # 있으면 자동으로 다시 올리지 않는다(사람 확인)
_KEYS = ("source", "short_id", "made_at")
POSTS = "posts.json"  # devlog.post의 게시 기록(post가 이 모듈을 import하므로 이름만 같이 둔다)
VAR = "var-"  # 커머스 변형 앞머리(설계 commerce-3a-posting 9장 D3). 3A 기간에는 먼저 고른다(D5)
PAUSE_VAR = "PAUSE-var"  # queue/에 이 파일이 있으면 변형을 넣지도 고르지도 않는다(D11)


def add(base: Path, source: str, short_id: str, reel: Path, caption: str, meta: dict,
        now: datetime | None = None, extra: dict[str, str] | None = None) -> Path:
    """항목 폴더를 만든다. meta.json은 마지막에 써서 덜 쓴 항목이 안 보이게 한다.

    캡션은 줄바꿈을 바꾸지 않고 그대로 쓴다(검사한 sha256과 같아야 한다). extra(파일 이름 -> 내용)도 meta.json 전에 쓴다.
    """
    folder = base / QUEUE / f"{source}-{short_id}"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reel, folder / "reel.mp4")
    (folder / "caption.txt").write_text(caption, encoding="utf-8", newline="")
    for name, text in (extra or {}).items():
        (folder / name).write_text(text, encoding="utf-8")
    made_at = (now or datetime.now(timezone.utc)).isoformat()
    full = {**meta, "source": source, "short_id": short_id, "made_at": made_at}
    _write_meta(folder, full)
    return folder


def _write_meta(folder: Path, meta: dict) -> None:
    """임시 파일에 쓰고 이름을 바꿔 반쯤 쓴 meta.json이 보이지 않게 한다."""
    tmp = folder / "meta.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, folder / "meta.json")


def _meta(folder: Path) -> dict:
    return json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def read_meta(folder: Path) -> dict | None:
    """읽지 못하거나 필요한 키가 없으면 None."""
    try:
        meta = _meta(folder)
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) and all(k in meta for k in _KEYS) else None


def _complete(base: Path) -> list[Path]:
    root = base / QUEUE
    if not root.is_dir():
        return []
    return [d for d in root.iterdir() if d.is_dir() and d.name != FAILED and all((d / f).exists() for f in _FILES)]


def _ready(folder: Path) -> bool:
    return not any((folder / f).exists() for f in _HOLD) and read_meta(folder) is not None


def posted_sources(base: Path) -> set[str]:
    """이미 게시한 원본: posts.json과 beforeafter/*/published.json의 source. 내린 게시(removed_at)도 센다."""
    path = base / POSTS
    records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    found = {r["source"] for r in records if r.get("source")}
    for marker in (base / POSTED).glob("*/published.json"):
        rec = json.loads(marker.read_text(encoding="utf-8"))
        if rec.get("source"):
            found.add(rec["source"])
    return found


def _ready_items(base: Path) -> list[Path]:
    return [d for d in _complete(base) if _ready(d)]


def items(base: Path) -> list[Path]:
    """올릴 수 있는 항목(세 파일, 읽히는 meta, 게시 표시 없음, 원본을 아직 올리지 않음)을 만든 시각 순으로 돌려준다.

    원본 하나로는 한 편만 올린다(사용자 결정 2026-12-15).
    """
    done = posted_sources(base)
    return sorted((d for d in _ready_items(base) if _meta(d)["source"] not in done), key=lambda d: _meta(d)["made_at"])


def repeats(base: Path) -> list[Path]:
    """올릴 준비는 됐지만 같은 원본을 이미 올려 건너뛰는 항목."""
    done = posted_sources(base)
    return sorted(d for d in _ready_items(base) if _meta(d)["source"] in done)


def held(base: Path) -> list[Path]:
    """세 파일은 있지만 게시 표시가 있거나 meta가 깨져 사람이 봐야 하는 항목."""
    return sorted(d for d in _complete(base) if not _ready(d))


def queued_sources(base: Path) -> set[str]:
    """대기열(실패해 옮긴 항목은 빼고)에 있는 항목의 source."""
    return {m["source"] for m in map(read_meta, _complete(base)) if m}


def var_paused(base: Path) -> bool:
    return (base / QUEUE / PAUSE_VAR).exists()


def reject(folder: Path) -> Path:
    """바로 queue/failed/로 옮긴다(게시 직전 재확인 실패)."""
    dest = folder.parent / FAILED / folder.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))
    return dest


def fail(folder: Path) -> bool:
    """게시 실패를 meta에 센다. MAX_FAILURES번째면 queue/failed/로 옮기고 True.

    publishing.json이 남은 항목은 올라갔을 수 있어 옮기지 않는다(held로 사람에게 알린다).
    """
    meta = _meta(folder)
    meta["failures"] = meta.get("failures", 0) + 1
    _write_meta(folder, meta)
    if meta["failures"] < MAX_FAILURES or (folder / "publishing.json").exists():
        return False
    dest = folder.parent / FAILED / folder.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(folder), str(dest))
    return True


def pick(base: Path, last_source: str | None) -> Path | None:
    """직전과 다른 source의 첫 항목, 없으면 첫 항목. var- 항목을 먼저 본다(3A 기간, 설계 D5).

    PAUSE_VAR가 있으면 var- 항목은 고르지 않는다(다른 항목은 그대로).
    """
    paused = var_paused(base)
    found = [d for d in items(base) if not (paused and _meta(d)["source"].startswith(VAR))]
    found.sort(key=lambda d: not _meta(d)["source"].startswith(VAR))  # 안정 정렬이라 같은 무리 안은 만든 시각 순
    for d in found:
        if _meta(d)["source"] != last_source:
            return d
    return found[0] if found else None


def used(base: Path) -> set[tuple[str, str]]:
    """대기열(실패해 옮긴 항목 포함)과 게시 기록에 남은 (source, short_id) 짝."""
    failed = [d for d in (base / QUEUE / FAILED).glob("*") if d.is_dir()]
    metas = [m for m in map(read_meta, _complete(base) + failed) if m]
    pairs = {(m["source"], m["short_id"]) for m in metas}
    for path in (base / POSTED).glob("*/published.json"):
        rec = json.loads(path.read_text(encoding="utf-8"))
        if "source" in rec and "short_id" in rec:
            pairs.add((rec["source"], rec["short_id"]))
    return pairs


def source_count(base: Path, source: str) -> int:
    return sum(1 for s, _ in used(base) if s == source)
