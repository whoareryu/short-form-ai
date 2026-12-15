"""권리 기록 검사(로드맵 1D): 쓰는 자산마다 studio/rights.json에 규칙에 맞는 출처·라이선스·동의 기록이 있는지 본다.

    worker/.venv/bin/python -m harness.checks.rights_check [자산 파일·폴더 ...] [--manifest studio/rights.json] \
        [--json OUT] [--threshold 이름=값]

자산을 주면 그 파일들(폴더는 안의 모든 파일, 숨김 제외)을 기록의 path와 맞춰 보고, 안 주면 기록 전부를 본다.
`rights_manifest` = 규칙에 맞는 기록이 있는 자산 비율. 기준 미달이면 종료 코드 1. 규칙은 studio/rights.py의 problems.
"""

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

from studio import ROOT
from studio.rights import MANIFEST, load_manifest, problems

# 통과 기준. 여기 한곳에만 둔다. 지표 이름·기준은 docs/plans/commerce-ax-roadmap.md 5장이 원본이다.
THRESHOLDS = {"rights_manifest": 1.0}


def _files(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        if p.is_dir():
            out += sorted(f for f in p.rglob("*") if f.is_file() and not any(s.startswith(".") for s in f.relative_to(p).parts))
        else:
            out.append(p)
    return out


def check(records: list[dict], assets: list[Path] | None, today: date, thresholds: dict = THRESHOLDS,
          root: Path = ROOT) -> dict:
    dup = {k for k, n in Counter(r.get("id") for r in records).items() if n > 1}
    issues = {}
    for r in records:
        found = problems(r, today, root) + (["id 중복"] if r.get("id") in dup else [])
        issues[r.get("id") or "?"] = found
    if assets is None:
        report = {rid: found for rid, found in issues.items()}
    else:
        by_path = {(root / r["path"]).resolve(): r for r in records if r.get("path")}
        report = {}
        for f in _files(assets):
            rec = by_path.get(f.resolve())
            name = str(f)
            report[name] = ["기록 없음"] if rec is None else issues[rec.get("id") or "?"]
    ok = sum(1 for v in report.values() if not v)
    value = ok / len(report) if report else 1.0  # 볼 자산이 없으면 어긋난 것도 없다(개수를 함께 적는다)
    t = THRESHOLDS | thresholds
    metric = {"value": round(value, 4), "passed": value >= t["rights_manifest"], "threshold": t["rights_manifest"],
              "assets": len(report)}
    failed = [] if metric["passed"] else ["rights_manifest"]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": {"rights_manifest": metric},
            "problems": {k: v for k, v in report.items() if v}}


def _threshold(text: str) -> tuple[str, float]:
    name, sep, value = text.partition("=")
    if not sep or name not in THRESHOLDS:
        raise argparse.ArgumentTypeError(f"이름=값 꼴, 이름은 {', '.join(THRESHOLDS)}")
    return name, float(value)


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description="자산 권리 기록을 판정한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("assets", nargs="*", type=Path, help="볼 자산 파일·폴더(없으면 기록 전부)")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    parser.add_argument("--threshold", type=_threshold, action="append", default=[], metavar="이름=값")
    args = parser.parse_args(argv)
    result = check(load_manifest(args.manifest), args.assets or None, today or date.today(),
                   THRESHOLDS | dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        m = result["metrics"]["rights_manifest"]
        print(f"{'통과' if m['passed'] else '실패'}  rights_manifest = {m['value']}(자산 {m['assets']}개)")
        for name, why in result["problems"].items():
            print(f"  {name}: {', '.join(why)}")
    else:
        print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
