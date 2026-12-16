"""권리 기록 검사(로드맵 1D): 쓰는 자산마다 studio/rights.json에 규칙에 맞는 출처·라이선스·동의 기록이 있는지 본다.

    worker/.venv/bin/python -m harness.checks.rights_check [자산 파일·폴더 ...] [--manifest studio/rights.json] \
        [--json OUT] [--threshold 이름=값]

자산을 주면 그 파일들(폴더는 안의 모든 파일, 숨김 제외)을 기록의 path와 맞춰 보고, 안 주면 기록 전부를 본다.
변형 폴더(studio.variants 결과: meta.json이 있는 편 폴더나 그런 편을 담은 배치 폴더)는 편별 meta.json의 rights 칸으로
본다(2026-12-16, 사용자): 기록마다 규칙(problems: 출처·라이선스·sha256 등) + 파일 있음 + sha256·사람·실존 브랜드 칸,
만든 사진(ai_generated)은 생성 모델(model)과 프롬프트 참조(prompt_ref "편 폴더 안 파일#번호")가 실제 프롬프트를 가리켜야
하고, 기준 상품 사진은 rights.json에 같은 path·sha256 기록이 있어야 한다. 캐릭터 없는 편에 사람이 나오면 안 된다.
편 폴더의 그림(png·jpg)은 모두 rights 칸의 어떤 기록과 sha256이 같아야 한다(product.png 같은 복사본 포함).
`rights_manifest` = 규칙에 맞는 기록이 있는 자산 비율. 기준 미달이면 종료 코드 1. 자산별 판정은 studio/rights.py의
asset_report(기록 규칙은 problems).
"""

import argparse
import json
from datetime import date
from pathlib import Path

from studio import ROOT
from studio.rights import MANIFEST, asset_report, load_manifest

# 통과 기준. 여기 한곳에만 둔다. 지표 이름·기준은 docs/plans/commerce-ax-roadmap.md 5장이 원본이다.
THRESHOLDS = {"rights_manifest": 1.0}


def check(records: list[dict], assets: list[Path] | None, today: date, thresholds: dict = THRESHOLDS,
          root: Path = ROOT) -> dict:
    report = asset_report(records, assets, today, root)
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
