"""트렌드 수집 검사(로드맵 1A): studio/data의 jsonl을 세어 수집이 기준을 넘는지 판정한다.

    worker/.venv/bin/python -m harness.checks.trend_check [--data studio/data] [--json OUT] [--threshold 이름=값]

- `trend_items`: 필수 필드가 있는 YouTube 영상 중 id가 중복 없는 수. 범주(category)도 trend_categories개 이상이어야 통과
- `quota_units_per_day`: quota.jsonl 호출 기록을 태평양 시각 날짜별로 더한 최댓값. 기록이 없으면 재지 못해 실패
- `shopping_series`: 주 단위로 shopping_min_weeks개 이상 점이 있는 네이버 분야 추세 수
하나라도 실패하면 종료 코드 1이다. 파일 이름은 studio/trends.py와 같다.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from studio.trends import DATA, NAVER_FILE, QUOTA_FILE, YOUTUBE_FILE, read_jsonl

# 통과 기준. 여기 한곳에만 둔다. 지표 이름·기준은 docs/plans/commerce-ax-roadmap.md 5장이 원본이다.
THRESHOLDS = {
    "trend_items": 500,  # 중복 없는 영상 최소
    "trend_categories": 5,  # trend_items에 딸린 범주 수 최소
    "quota_units_per_day": 8000,  # 하루 YouTube 할당 사용 최대
    "shopping_series": 10,  # 분야 추세 최소
    "shopping_min_weeks": 48,  # 12개월 주 단위 추세로 칠 최소 점 수(앞뒤 덜 찬 주를 감안)
}
YOUTUBE_FIELDS = ("id", "title", "category", "published_at", "fetched_at")


def check(data: Path, thresholds: dict = THRESHOLDS) -> dict:
    t = THRESHOLDS | thresholds
    videos = [r for r in read_jsonl(data / YOUTUBE_FILE)
              if r.get("source") == "youtube" and all(r.get(k) not in (None, "") for k in YOUTUBE_FIELDS)]
    counts = Counter(r["id"] for r in videos)
    unique = len(counts)
    categories = len({r["category"] for r in videos})
    items = {"value": unique, "passed": unique >= t["trend_items"] and categories >= t["trend_categories"],
             "threshold": t["trend_items"], "categories": categories, "category_threshold": t["trend_categories"],
             "duplicate_rows": sum(n - 1 for n in counts.values())}

    per_day: dict[str, int] = defaultdict(int)
    for r in read_jsonl(data / QUOTA_FILE):
        per_day[r["pt_date"]] += int(r["units"])
    peak = max(per_day.values()) if per_day else None
    quota = {"value": peak, "passed": peak is not None and peak <= t["quota_units_per_day"],
             "threshold": t["quota_units_per_day"], "days": dict(sorted(per_day.items()))}

    series = [r for r in read_jsonl(data / NAVER_FILE)
              if r.get("source") == "naver" and r.get("time_unit") == "week"
              and len([p for p in r.get("data", []) if "period" in p and "ratio" in p]) >= t["shopping_min_weeks"]]
    n_series = len({r["id"] for r in series})
    shopping = {"value": n_series, "passed": n_series >= t["shopping_series"], "threshold": t["shopping_series"]}

    metrics = {"trend_items": items, "quota_units_per_day": quota, "shopping_series": shopping}
    failed = [name for name, m in metrics.items() if not m["passed"]]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics}


def _threshold(text: str) -> tuple[str, float]:
    name, sep, value = text.partition("=")
    if not sep or name not in THRESHOLDS:
        raise argparse.ArgumentTypeError(f"이름=값 꼴, 이름은 {', '.join(THRESHOLDS)}")
    return name, float(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="트렌드 수집 결과를 판정한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    result = check(args.data, THRESHOLDS | dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        for name, m in result["metrics"].items():
            print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}")
    else:
        print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
