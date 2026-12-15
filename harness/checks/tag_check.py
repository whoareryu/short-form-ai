"""태깅 검사(1B): LLM 태깅을 사람 정답 라벨과 비교한다(docs/plans/commerce-ax-roadmap.md 5장 1B).

    worker/.venv/bin/python -m harness.checks.tag_check <정답.csv|정답.jsonl> <태깅.jsonl> [--json OUT] [--threshold 이름=값]

정답은 studio.tag template이 만든 CSV(또는 같은 칸의 jsonl): id, hook, format, cta(빈칸 허용). 태깅은 studio.tag run 결과
(행마다 id와 tags{hook, format, cta}). 지표는 모두 최솟값 기준이고 하나라도 못 넘으면 종료 코드 1이다.
- tag_schema_valid: 태깅 행 중 분류 체계 값만 쓴 비율. 정답에 있는데 태깅에 없는 영상도 실패로 센다
- tag_agreement_hook·tag_agreement_format: 정답 대비 일치율(태깅이 없거나 틀린 형식이면 불일치)
- tag_samples: 정답 편수(로드맵: 사람 정답 60편)
Cohen κ(hook·format·cta)와 cta 일치율은 기록만 한다.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from studio.schema import TrendTags, taxonomy_values  # noqa: E402

# 통과 기준(최솟값). 여기 한곳에만 두고 --threshold 이름=값으로 덮어쓴다. 지표 이름은 로드맵이 원본이다.
THRESHOLDS = {
    "tag_schema_valid": 1.0,
    "tag_agreement_hook": 0.70,
    "tag_agreement_format": 0.80,
    "tag_samples": 60,
}
DIMENSIONS = ("hook", "format", "cta")
MISSING = "__missing__"  # 태깅이 없거나 형식이 틀린 영상의 예측 값


def read_rows(path: Path) -> list[dict]:
    if path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_gold(rows: list[dict]) -> tuple[dict[str, dict[str, str]], list[str]]:
    """정답 {id: {hook, format, cta}}와 오류 목록. hook·format은 필수, cta는 빈칸이면 비교에서 뺀다."""
    gold, errors = {}, []
    for n, row in enumerate(rows, 1):
        vid = str(row.get("id") or "").strip()
        labels = {d: str(row.get(d) or "").strip() for d in DIMENSIONS}
        if not vid:
            errors.append(f"{n}행: id가 비었다")
            continue
        if vid in gold:
            errors.append(f"{n}행: id {vid}가 겹친다")
        for d in DIMENSIONS:
            if not labels[d]:
                if d != "cta":
                    errors.append(f"{n}행({vid}): {d}가 비었다")
            elif labels[d] not in taxonomy_values(d):
                errors.append(f"{n}행({vid}): {d} 값 {labels[d]!r}이 분류 체계에 없다")
        gold[vid] = labels
    return gold, errors


def load_tagged(rows: list[dict]) -> tuple[dict[str, dict[str, str]], int, int]:
    """태깅 {id: 태그}(형식이 맞는 것만), 전체 행 수, 형식이 맞는 행 수."""
    tagged, valid = {}, 0
    for row in rows:
        try:
            tags = TrendTags.model_validate(row.get("tags"))
        except ValidationError:
            continue
        valid += 1
        tagged[str(row.get("id"))] = tags.model_dump()
    return tagged, len(rows), valid


def kappa(gold: list[str], pred: list[str]) -> float | None:
    """Cohen κ. 표본이 없으면 None, 우연 일치가 1이면(한 값뿐) 완전 일치일 때 1.0, 아니면 0.0."""
    n = len(gold)
    if n == 0:
        return None
    po = sum(g == p for g, p in zip(gold, pred)) / n
    cg, cp = Counter(gold), Counter(pred)
    pe = sum(cg[c] * cp[c] for c in cg) / (n * n)
    if pe == 1:
        return 1.0 if po == 1 else 0.0
    return round((po - pe) / (1 - pe), 4)


def _metric(value, threshold) -> dict:
    return {"value": value, "threshold": threshold, "passed": value is not None and value >= threshold}


def evaluate(gold_rows: list[dict], tagged_rows: list[dict], thresholds: dict = THRESHOLDS) -> dict:
    t = THRESHOLDS | thresholds
    gold, errors = load_gold(gold_rows)
    tagged, total, valid = load_tagged(tagged_rows)
    missing = [vid for vid in gold if vid not in tagged]
    absent = [vid for vid in gold if vid not in {str(r.get("id")) for r in tagged_rows}]  # 행 자체가 없는 정답 영상
    schema_valid = round(valid / (total + len(absent)), 4) if total + len(absent) else None

    recorded: dict = {"gold": len(gold), "tagged_rows": total, "tagged_valid": valid, "missing_in_tagged": missing}
    agreement = {}
    for d in DIMENSIONS:
        ids = [vid for vid, g in gold.items() if g[d]]
        g = [gold[vid][d] for vid in ids]
        p = [tagged.get(vid, {}).get(d, MISSING) for vid in ids]
        agreement[d] = round(sum(a == b for a, b in zip(g, p)) / len(ids), 4) if ids else None
        recorded[f"kappa_{d}"] = kappa(g, p)
        recorded[f"mismatch_{d}"] = [{"id": vid, "gold": a, "tagged": b} for vid, a, b in zip(ids, g, p) if a != b]
    recorded["agreement_cta"] = agreement["cta"]

    metrics = {
        "tag_schema_valid": _metric(schema_valid, t["tag_schema_valid"]),
        "tag_agreement_hook": _metric(agreement["hook"], t["tag_agreement_hook"]),
        "tag_agreement_format": _metric(agreement["format"], t["tag_agreement_format"]),
        "tag_samples": _metric(len(gold), t["tag_samples"]),
    }
    failed = [name for name, m in metrics.items() if not m["passed"]]
    if errors:
        failed.append("gold_labels")
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics, "recorded": recorded,
            "gold_errors": errors}


def _threshold(text: str) -> tuple[str, float]:
    name, _, value = text.partition("=")
    if name not in THRESHOLDS or not value:
        raise argparse.ArgumentTypeError(f"기준은 이름=값이고 이름은 {', '.join(THRESHOLDS)} 중 하나다: {text}")
    return name, float(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LLM 태깅을 사람 정답과 비교한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("gold", type=Path, help="정답 라벨 CSV 또는 jsonl")
    parser.add_argument("tagged", type=Path, help="studio.tag run 결과 jsonl")
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    result = evaluate(read_rows(args.gold), read_rows(args.tagged), dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        for name, m in result["metrics"].items():
            print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}")
        for e in result["gold_errors"]:
            print(f"정답 오류  {e}")
    else:
        print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
