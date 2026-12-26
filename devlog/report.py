"""형식별 인사이트 보고: 전후 비교 인사이트를 모으고 개발 일지와 함께 조회수 2000 대비 진척을 본다. python -m devlog.report"""
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from devlog import ROOT
from devlog.hashtags import INSIGHT_DELAY, _days, _read
from devlog.reelqueue import POSTED

GOAL = 2000
RECENT = 7
NAMES = {"devlog": "개발 일지", "beforeafter": "전후 비교"}


def collect_beforeafter(base: Path, fetch: Callable[[str], dict | None], now: datetime) -> int:
    """hashtags.collect와 같은 규칙으로 전후 비교 게시물의 인사이트를 저장한다."""
    saved = 0
    for d in _days(base / POSTED):
        if (d / "insights.json").exists():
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


def rows(base: Path) -> list[dict]:
    out = []
    for kind, root in (("devlog", base), ("beforeafter", base / POSTED)):
        for d in _days(root):
            ins = _read(d / "insights.json")
            if ins and "views" in ins:
                out.append({"date": d.name, "kind": kind, "views": ins["views"],
                            "skip_rate": ins.get("reels_skip_rate"),
                            "watch_ms": ins.get("ig_reels_avg_watch_time")})
    return sorted(out, key=lambda r: r["date"])


def _mean(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def summary(rows: list[dict]) -> dict[str, dict]:
    out = {}
    for kind in NAMES:
        mine = [r for r in rows if r["kind"] == kind]
        if not mine:
            continue
        avg = sum(r["views"] for r in mine[-RECENT:]) / len(mine[-RECENT:])
        watch = _mean([r["watch_ms"] for r in mine])
        best = max(mine, key=lambda r: r["views"])
        out[kind] = {
            "count": len(mine), "recent_avg": avg, "goal_pct": round(avg / GOAL * 100),
            "over_goal": sum(r["views"] >= GOAL for r in mine),
            "skip_rate": _mean([r["skip_rate"] for r in mine]),
            "watch_s": None if watch is None else round(watch / 1000, 1),
            "best": {"date": best["date"], "views": best["views"]},
        }
    return out


def render(summary: dict[str, dict]) -> str:
    if not summary:
        return "아직 모인 인사이트가 없다"
    lines = [f"목표: 한 편에 조회수 {GOAL}"]
    for kind, s in summary.items():
        line = (f"{NAMES[kind]} {s['count']}편: 최근 평균 {s['recent_avg']:.0f}"
                f"(목표의 {s['goal_pct']}%), 목표 넘은 편 {s['over_goal']}, "
                f"최고 {s['best']['views']}({s['best']['date']})")
        if s["skip_rate"] is not None:
            line += f", 건너뜀 {s['skip_rate']:.0f}%"
        if s["watch_s"] is not None:
            line += f", 평균 시청 {s['watch_s']}초"
        lines.append(line)
    return "\n".join(lines)


def main() -> int:
    print(render(summary(rows(ROOT / "devlog" / "out"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
