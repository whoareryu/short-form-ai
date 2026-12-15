"""샷 분해·교체 행렬 검사(로드맵 2A). 정답 컷과 studio.shots 결과, studio.matrix 결과를 판정한다.

    worker/.venv/bin/python -m harness.checks.shot_check <정답 폴더> <샷 폴더> <행렬.json> [--json OUT] [--threshold 이름=값]

- shot_split_f1: 레퍼런스마다 정답 컷과 찾은 컷을 ±tolerance(정답 파일, 기본 0.2초) 안에서 한 번씩만 짝지어 F1을 내고
  레퍼런스 평균을 낸다(레퍼런스마다 같은 무게). 정답 폴더의 `*.gold.json`마다 샷 폴더의 `<reference_id>.json`을 본다.
  결과가 없는 레퍼런스는 F1 0이다. 레퍼런스가 SHOT_REFS편보다 적으면 실패한다.
- matrix_unique: 행렬의 중복 없는 조합 비율.
- matrix_even: 후보 수 한도(캐릭터 ≤ 3, 제품 ≤ 5, 배경 ≤ 6)를 지키고 슬롯마다 값별 횟수 차이가 1 이하이면 1.
- rights_manifest: 레퍼런스 id마다 studio/rights.json에 reference_video 기록이 있고 규칙(rights.problems)을 지킨다.
"""

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from studio import ROOT
from studio.matrix import LIMITS, limit_problems
from studio.rights import load_manifest, problems

# 통과 기준. 여기 한곳에만 둔다. 지표 이름·기준은 docs/plans/commerce-ax-roadmap.md 5장이 원본이다.
THRESHOLDS = {"shot_split_f1": 0.85, "matrix_unique": 1.0, "matrix_even": 1.0, "rights_manifest": 1.0}
SHOT_REFS = 3
TOLERANCE = 0.2


def match_f1(gold: list[float], found: list[float], tol: float = TOLERANCE) -> tuple[float, int]:
    """(F1, 맞은 수). 가까운 짝부터 한 번씩만 짝짓는다. 둘 다 비면 1."""
    pairs = sorted((abs(g - f), i, j) for i, g in enumerate(gold) for j, f in enumerate(found) if abs(g - f) <= tol + 1e-9)
    used_g, used_f = set(), set()
    for _, i, j in pairs:
        if i not in used_g and j not in used_f:
            used_g.add(i)
            used_f.add(j)
    tp = len(used_g)
    total = len(gold) + len(found)
    return (2 * tp / total if total else 1.0), tp


def matrix_values(matrix: dict) -> tuple[float, int, list[str]]:
    rows = matrix.get("rows") or []
    keys = [tuple(sorted(r.items())) for r in rows]
    unique = len(set(keys)) / len(keys) if keys else 0.0
    found = limit_problems(matrix.get("candidates") or {})
    for slot, values in (matrix.get("candidates") or {}).items():
        if slot not in LIMITS or not values:
            continue
        count = Counter(r.get(slot) for r in rows)
        unknown = set(count) - set(values)
        if unknown:
            found.append(f"{slot}에 후보 밖 값 {sorted(map(str, unknown))}")
        spread = [count[v] for v in values]
        if max(spread) - min(spread) > 1:
            found.append(f"{slot} 값별 횟수가 고르지 않다 {dict(zip(values, spread))}")
    if not rows:
        found.append("행렬이 비었다")
    return round(unique, 4), int(not found), found


def check(gold_dir: Path, shots_dir: Path, matrix: dict, today: date, thresholds: dict = THRESHOLDS,
          records: list[dict] | None = None, root: Path = ROOT) -> dict:
    records = load_manifest() if records is None else records
    by_id = {r.get("id"): r for r in records}
    refs, problems_found = [], {}
    for path in sorted(gold_dir.glob("*.gold.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        ref = gold["reference_id"]
        pred_path = shots_dir / f"{ref}.json"
        found = json.loads(pred_path.read_text(encoding="utf-8"))["cuts"] if pred_path.is_file() else None
        f1, tp = match_f1(gold["cuts"], found or [], gold.get("tolerance", TOLERANCE))
        rec = by_id.get(ref)
        why = ["권리 기록 없음"] if rec is None else problems(rec, today, root) + (
            [] if rec.get("kind") == "reference_video" else ["kind가 reference_video가 아니다"])
        if found is None:
            why.append("샷 결과 없음")
        refs.append({"reference_id": ref, "gold": len(gold["cuts"]), "found": len(found or []), "matched": tp,
                     "f1": round(f1, 4), "rights_ok": rec is not None and not [w for w in why if w != "샷 결과 없음"]})
        if why:
            problems_found[ref] = why
    if len(refs) < SHOT_REFS:
        problems_found["refs"] = [f"레퍼런스 {len(refs)}편(최소 {SHOT_REFS})"]
    unique, even, matrix_problems = matrix_values(matrix)
    if matrix_problems:
        problems_found["matrix"] = matrix_problems
    values = {
        "shot_split_f1": round(sum(r["f1"] for r in refs) / len(refs), 4) if len(refs) >= SHOT_REFS else 0.0,
        "matrix_unique": unique,
        "matrix_even": even,
        "rights_manifest": round(sum(r["rights_ok"] for r in refs) / len(refs), 4) if refs else 0.0,
    }
    t = THRESHOLDS | thresholds
    metrics = {k: {"value": v, "threshold": t[k], "passed": v >= t[k]} for k, v in values.items()}
    failed = [k for k, m in metrics.items() if not m["passed"]]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics, "refs": refs,
            "problems": problems_found}


def _threshold(text: str) -> tuple[str, float]:
    name, sep, value = text.partition("=")
    if not sep or name not in THRESHOLDS:
        raise argparse.ArgumentTypeError(f"이름=값 꼴, 이름은 {', '.join(THRESHOLDS)}")
    return name, float(value)


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description="샷 분해·교체 행렬 검사(실패가 있으면 종료 코드 1)")
    parser.add_argument("gold", type=Path, help="정답 폴더(*.gold.json)")
    parser.add_argument("shots", type=Path, help="studio.shots 결과 폴더(<reference_id>.json)")
    parser.add_argument("matrix", type=Path, help="studio.matrix 결과 JSON")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    matrix = json.loads(args.matrix.read_text(encoding="utf-8"))
    result = check(args.gold, args.shots, matrix, today or date.today(), dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    for name, m in result["metrics"].items():
        print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}", file=sys.stderr)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
