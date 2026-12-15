"""기획 검사(1C): 기획 폴더의 JSON이 스키마를 지키고 근거가 있는지 판정한다(docs/plans/commerce-ax-roadmap.md 5장 1C).

    worker/.venv/bin/python -m harness.checks.plan_check <폴더> [--trends a.jsonl ...] [--json OUT] [--threshold 이름=값]

폴더의 *.json은 기획 하나씩(studio.schema.Plan), runs.jsonl은 studio.plan이 남긴 시도 기록(행마다 id, attempts, passed)이다.
기획 하나 = 시도 기록의 id와 파일 이름(확장자 뺀)을 합친 목록의 한 항목. 지표는 모두 최솟값 기준이고 하나라도 못 넘으면
종료 코드 1이다.
- plan_schema_pass_first: 시도 기록 중 첫 응답으로 통과했고 파일도 스키마를 지키는 비율(시도 기록이 없으면 잴 수 없어 실패)
- plan_schema_pass: 항목 중 파일이 있고 스키마(분류 체계 값, 근거 ID 3개 이상 포함)를 지키는 비율(다시 묻기 뒤)
- plan_grounded: 항목 중 스키마를 지키고 근거 ID가 모두 생성 때 준 목록(meta.inputs)에 있는 비율. --trends를 주면
  yt: 근거가 그 트렌드 파일에도 있어야 한다
- plan_samples: 항목 수(로드맵: 표본 20건)
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from studio.schema import Plan, TrendItem  # noqa: E402

# 통과 기준(최솟값). 여기 한곳에만 두고 --threshold 이름=값으로 덮어쓴다. 지표 이름은 로드맵이 원본이다.
THRESHOLDS = {
    "plan_schema_pass_first": 0.90,
    "plan_schema_pass": 1.0,
    "plan_grounded": 1.0,
    "plan_samples": 20,
}
RUNS = "runs.jsonl"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def trend_ids(paths: list[Path]) -> set[str]:
    ids = set()
    for path in paths:
        for row in _jsonl(path):
            try:
                ids.add(TrendItem.model_validate(row).evidence_id)
            except ValidationError:
                continue
    return ids


def grounded(plan: Plan, trends: set[str] | None) -> str | None:
    """근거가 맞으면 None, 아니면 까닭."""
    if plan.meta is None:
        return "meta.inputs(생성 때 준 근거 목록)가 없다"
    outside = [e for e in plan.concept.evidence if e not in plan.meta.inputs]
    if outside:
        return f"생성 때 주지 않은 근거 ID: {outside}"
    if trends is not None:
        unknown = [e for e in plan.concept.evidence if e.startswith("yt:") and e not in trends]
        if unknown:
            return f"트렌드 파일에 없는 근거 ID: {unknown}"
    return None


def _metric(value, threshold) -> dict:
    return {"value": value, "threshold": threshold, "passed": value is not None and value >= threshold}


def evaluate(folder: Path, trends: set[str] | None = None, thresholds: dict = THRESHOLDS) -> dict:
    t = THRESHOLDS | thresholds
    runs = _jsonl(folder / RUNS) if (folder / RUNS).exists() else None
    files = {p.stem: p for p in sorted(folder.glob("*.json"))}
    ids = list(dict.fromkeys([str(r.get("id")) for r in runs or []] + list(files)))

    valid: dict[str, Plan] = {}
    problems: dict[str, str] = {}
    for pid in ids:
        if pid not in files:
            problems[pid] = "기획 파일이 없다(생성 실패)"
            continue
        try:
            plan = Plan.model_validate_json(files[pid].read_text(encoding="utf-8"))
        except ValidationError as e:
            problems[pid] = f"스키마 오류: {e.errors(include_url=False)}"[:500]
            continue
        if plan.concept.id != pid:
            problems[pid] = f"파일 이름과 concept.id({plan.concept.id})가 다르다"
            continue
        valid[pid] = plan
    ungrounded = {pid: why for pid, plan in valid.items() if (why := grounded(plan, trends))}

    n = len(ids)
    first = None
    if runs:
        first = round(sum(1 for r in runs if r.get("passed") is True and r.get("attempts") == 1
                          and str(r.get("id")) in valid) / len(runs), 4)
    metrics = {
        "plan_schema_pass_first": _metric(first, t["plan_schema_pass_first"]),
        "plan_schema_pass": _metric(round(len(valid) / n, 4) if n else None, t["plan_schema_pass"]),
        "plan_grounded": _metric(round((len(valid) - len(ungrounded)) / n, 4) if n else None, t["plan_grounded"]),
        "plan_samples": _metric(n, t["plan_samples"]),
    }
    failed = [name for name, m in metrics.items() if not m["passed"]]
    recorded = {"plans": n, "runs": len(runs) if runs is not None else None, "valid": len(valid),
                "trends_checked": trends is not None, "schema_problems": problems, "ungrounded": ungrounded}
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics, "recorded": recorded}


def _threshold(text: str) -> tuple[str, float]:
    name, _, value = text.partition("=")
    if name not in THRESHOLDS or not value:
        raise argparse.ArgumentTypeError(f"기준은 이름=값이고 이름은 {', '.join(THRESHOLDS)} 중 하나다: {text}")
    return name, float(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="기획 폴더의 스키마·근거를 판정한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--trends", type=Path, action="append", help="근거 대조용 트렌드 jsonl(여러 번)")
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    trends = trend_ids(args.trends) if args.trends else None
    result = evaluate(args.folder, trends, dict(args.threshold))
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
