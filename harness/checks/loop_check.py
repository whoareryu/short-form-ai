"""성과 연결 검사(로드맵 3B): 게시물 ↔ 기획 ID ↔ 태그 연결과 주간 보고의 태그별 표·제안을 판정한다.

    worker/.venv/bin/python -m harness.checks.loop_check [--base devlog/out] [--plans studio/library/plans]
        [--date YYYY-MM-DD] [--json OUT] [--threshold 이름=값]

규칙의 원본은 docs/design/devlog-insights-report.md 8장이다.
- insights_coverage: 분모(연결 시작일 뒤, 기존 생산 경로·내린 것 제외, 검사일 전 게시) 중 기획 파일이 있고 태그가 분류 체계
  기획용 값이며 게시 뒤 스냅숏에 조회수가 있는 비율. 분모가 0이면 값 없이 실패
- loop_report: 가장 최근 weekly-*.md에 태그 표·기획 제안 절이 있고 같은 이름의 .json이 읽힌다
- suggestion_hit: 이웃한 두 주에서 지난주 제안을 따른 편 중 조회가 지난주 기준선 이상인 비율. n이 기준 미만이면 판정 보류
하나라도 실패하면 종료 코드 1이다(판정 보류는 실패가 아니다).
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devlog.insights_report import PLAN_SECTION, REPORTS, SNAPSHOTS, TAG_DIMS, TAG_SECTION  # noqa: E402
from devlog.reelqueue import POSTS  # noqa: E402
from devlog.sources import KST  # noqa: E402
from studio.schema import PLANS, plan_values  # noqa: E402

# 통과 기준. 여기 한곳에만 둔다. 지표 이름·기준은 docs/plans/commerce-ax-roadmap.md 5장 3B가 원본이다.
THRESHOLDS = {
    "insights_coverage": 0.95,  # 최솟값
    "suggestion_hit": 0.5,  # 최솟값(표본이 suggestion_min_n 이상일 때만 판정)
    "suggestion_min_n": 6,
}
LINK_START = "2026-12-16"  # 이 날 앞 게시물은 기획 ID를 남길 길이 없었다(설계 8.3 제외 1)
OLD_PREFIXES = ("ba-", "promo-")  # 기획에서 나오지 않는 기존 대기열 경로(설계 8.3 제외 2)
JSON_KEYS = ("week", "start", "end", "posts", "linked", "baseline_views", "suggest")


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _exclusion(r: dict, today: str) -> str | None:
    """분모에서 빼는 까닭(설계 8.3) 또는 None."""
    if r["date"] < LINK_START:
        return "연결 전 게시"
    if r.get("removed_at"):
        return "내림"
    if not r.get("plan_id") and (r.get("kind") == "devlog" or (r.get("source") or "").startswith(OLD_PREFIXES)):
        return "기획 밖 생산 경로"
    if r["date"] >= today:
        return "판정 미룸(스냅숏 전)"
    return None


def plan_link_problem(plan_id, tags, plans: Path = PLANS) -> str | None:
    """기획 연결 판정(설계 8장 분자 조건 (가)(나)): 기획 파일이 있고 태그가 분류 체계 기획용 값인가. 맞으면 None.
    게시 전 검사(prepost_check 7번)도 같은 함수를 쓴다."""
    if not plan_id:
        return "기획 ID 없음"
    if not isinstance(plan_id, str) or "/" in plan_id or not (plans / f"{plan_id}.json").is_file():
        return "기획 파일 없음"
    if not isinstance(tags, dict) or any(tags.get(k) not in plan_values(k) for k in TAG_DIMS):
        return "태그가 분류 체계 밖"
    return None


def _problem(r: dict, plans: Path, viewed: dict[str, list[str]]) -> str | None:
    if problem := plan_link_problem(r.get("plan_id"), r.get("tags"), plans):
        return problem
    if not any(day > r["date"] for day in viewed.get(r["media_id"], [])):
        return "스냅숏에 조회수 없음"
    return None


def coverage(base: Path, plans: Path, today: str, t: dict) -> dict:
    records = _load(base / POSTS) or []
    viewed: dict[str, list[str]] = {}
    for path in sorted((base / SNAPSHOTS).glob("*.json")):
        snap = _load(path) or {}
        for mid, p in (snap.get("posts") or {}).items():
            if "views" in (p.get("metrics") or {}):
                viewed.setdefault(mid, []).append(snap.get("date", path.stem))
    excluded: dict[str, int] = {}
    problems: dict[str, str] = {}
    target = 0
    for r in records:
        why = _exclusion(r, today)
        if why:
            excluded[why] = excluded.get(why, 0) + 1
            continue
        target += 1
        if problem := _problem(r, plans, viewed):
            problems[r["media_id"]] = problem
    value = (target - len(problems)) / target if target else None
    return {"value": value, "passed": value is not None and value >= t["insights_coverage"],
            "threshold": t["insights_coverage"], "n": target, "excluded": excluded, "problems": problems,
            **({} if target else {"note": "대상 게시물 없음(판정 못 함)"})}


def _weeklies(base: Path) -> list[tuple[Path, dict | None]]:
    return [(md, _load(md.with_suffix(".json"))) for md in sorted((base / REPORTS).glob("weekly-*.md"))]


def loop_report(base: Path) -> dict:
    weeks = _weeklies(base)
    if not weeks:
        return {"value": False, "passed": False, "note": "주간 보고 파일 없음"}
    md, data = weeks[-1]
    text = md.read_text(encoding="utf-8")
    missing = [s for s in (TAG_SECTION, PLAN_SECTION) if s not in text]
    if not isinstance(data, dict) or any(k not in data for k in JSON_KEYS):
        missing.append(md.with_suffix(".json").name)
    return {"value": not missing, "passed": not missing, "report": md.name, "missing": missing}


def suggestion_hit(base: Path, t: dict) -> dict:
    data = [d for _, d in _weeklies(base) if isinstance(d, dict) and all(k in d for k in JSON_KEYS)]
    n = hits = 0
    for prev, cur in zip(data, data[1:]):
        nxt = (date.fromisoformat(prev["end"]) + timedelta(days=1)).isoformat()
        if cur["start"] != nxt or prev["baseline_views"] is None:
            continue
        picked = {k: v for k, v in prev["suggest"].items() if v}
        for r in cur["linked"]:
            if any(r["tags"].get(k) == v for k, v in picked.items()):
                n += 1
                hits += r["views"] >= prev["baseline_views"]
    value = hits / n if n else None
    if n < t["suggestion_min_n"]:
        return {"value": value, "passed": None, "n": n, "status": "판정 보류", "threshold": t["suggestion_hit"]}
    return {"value": value, "passed": value >= t["suggestion_hit"], "n": n, "threshold": t["suggestion_hit"]}


def check(base: Path, plans: Path = PLANS, today: str | None = None, thresholds: dict = THRESHOLDS) -> dict:
    t = THRESHOLDS | thresholds
    today = today or datetime.now(KST).date().isoformat()
    metrics = {"insights_coverage": coverage(base, plans, today, t), "loop_report": loop_report(base),
               "suggestion_hit": suggestion_hit(base, t)}
    failed = [name for name, m in metrics.items() if m["passed"] is False]
    return {"passed": not failed, "failed": failed, "thresholds": t, "date": today, "metrics": metrics}


def _threshold(text: str) -> tuple[str, float]:
    name, sep, value = text.partition("=")
    if not sep or name not in THRESHOLDS:
        raise argparse.ArgumentTypeError(f"이름=값 꼴, 이름은 {', '.join(THRESHOLDS)}")
    return name, float(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="성과 연결(3B)을 판정한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("--base", type=Path, default=ROOT / "devlog" / "out")
    parser.add_argument("--plans", type=Path, default=PLANS)
    parser.add_argument("--date", type=date.fromisoformat, help="검사일(기본 오늘, 한국 시간). 이날 게시물은 판정을 미룬다")
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    result = check(args.base, args.plans, args.date.isoformat() if args.date else None,
                   THRESHOLDS | dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        for name, m in result["metrics"].items():
            mark = {True: "통과", False: "실패", None: "보류"}[m["passed"]]
            print(f"{mark}  {name} = {m['value']}")
    else:
        print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
