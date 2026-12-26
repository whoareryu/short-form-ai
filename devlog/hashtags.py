"""해시태그 묶음 돌려 쓰기: 고르기, 인사이트 모으기, 교체(설계 9절)."""
import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

CORE = "#CutPick #개발일지"
SETS = {
    "A": "#영상편집자동화 #숏폼편집 #모자이크편집",
    "B": "#숏폼 #릴스 #영상편집",
    "C": "#유튜브쇼츠 #쇼츠편집 #자동편집",
    "D": "#AI영상편집 #AI툴 #생산성",
    "E": "#1인개발 #사이드프로젝트 #인디해커",
    "F": "#크리에이터 #유튜버 #편집자",
}
START = {"active": ["A", "B", "C"], "waiting": ["D", "E", "F"], "retired": []}
STATE_FILE = "hashtag-sets.json"
MIN_SAMPLES = 3
KEEP_RATIO = 0.8
INSIGHT_DELAY = timedelta(days=3)
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def load_state(base: Path) -> dict:
    path = base / STATE_FILE
    if not path.exists():
        return {k: list(v) for k, v in START.items()}
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(base: Path, state: dict) -> None:
    base.mkdir(parents=True, exist_ok=True)
    (base / STATE_FILE).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def tag_line(set_id: str) -> str:
    return f"{CORE} {SETS[set_id]}"


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _days(base: Path, skip: Path | None = None):
    if not base.is_dir():
        return
    for d in sorted(base.iterdir()):
        if d.is_dir() and _DAY.fullmatch(d.name) and d != skip:
            yield d


def choose(base: Path, day_dir: Path) -> str:
    existing = _read(day_dir / "hashtags.json")
    if existing:
        return existing["set"]
    active = load_state(base)["active"]
    used = dict.fromkeys(active, 0)
    for d in _days(base, skip=day_dir):
        tags = _read(d / "hashtags.json")
        pub = _read(d / "published.json")
        if tags and pub and pub.get("media_id") and tags["set"] in used:
            used[tags["set"]] += 1
    set_id = min(active, key=lambda s: used[s])
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "hashtags.json").write_text(
        json.dumps({"set": set_id, "tags": tag_line(set_id)}, ensure_ascii=False), encoding="utf-8")
    return set_id


def collect(base: Path, fetch: Callable[[str], dict | None], now: datetime) -> int:
    saved = 0
    for d in _days(base):
        if (d / "insights.json").exists() or not (d / "hashtags.json").exists():
            continue
        pub = _read(d / "published.json")
        if not pub or not pub.get("media_id") or not pub.get("at") or pub.get("removed_at"):  # 내린 게시물은 부르지 않는다
            continue
        if now - datetime.fromisoformat(pub["at"]) < INSIGHT_DELAY:
            continue
        result = fetch(pub["media_id"])
        if not result or "views" not in result:
            continue
        (d / "insights.json").write_text(json.dumps(result), encoding="utf-8")
        saved += 1
    return saved


def _views(base: Path) -> dict[str, list[int]]:
    views: dict[str, list[int]] = {}
    for d in _days(base):
        tags, ins = _read(d / "hashtags.json"), _read(d / "insights.json")
        if tags and ins:
            views.setdefault(tags["set"], []).append(ins["views"])
    return views


def rotate(base: Path, today: date) -> str | None:
    state = load_state(base)
    if not state["waiting"]:
        return None
    views = _views(base)
    if any(len(views.get(s, [])) < MIN_SAMPLES for s in state["active"]):
        return None
    avg = {s: sum(views[s]) / len(views[s]) for s in state["active"]}
    worst = min(reversed(state["active"]), key=lambda s: avg[s])
    best = max(avg.values())
    if avg[worst] >= best * KEEP_RATIO:
        return None
    new = state["waiting"].pop(0)
    state["active"].remove(worst)
    state["active"].append(new)
    state["retired"].append(worst)
    why = f"평균 조회수 {avg[worst]:.0f}, 1등 {best:.0f}의 {KEEP_RATIO:.0%} 미만"
    state.setdefault("history", []).append(
        {"date": today.isoformat(), "out": worst, "in": new, "why": why})
    save_state(base, state)
    return f"해시태그 묶음 {worst} 빼고 {new} 넣음: {why}"
