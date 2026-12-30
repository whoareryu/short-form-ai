"""프롬프트 해시 검사: 숏폼 나누기·말 판정 프롬프트가 바뀌었는데 그 해시의 평가 기록이 없으면 실패한다.
계획 docs/plans/llm-eval-set.md 4.5(사용자 결정 2026-12-31: 켠다). `scripts/check.sh`가 돌린다.

    worker/.venv/bin/python -m harness.checks.llm_prompt_check [--records harness/evalsets/llm/records.jsonl]

단계마다 지금 프롬프트 sha256(`harness/tools/evalkit/llmprompt.py`)과 같은 해시의 기록이 있어야 통과다.
- status "pass" 또는 "baseline": 평가 세트를 돌려 통과한 기록(llm_eval run/score --record가 쓴다). 그 줄의 세트 sha256이
  git의 사례 목록(`harness/evalsets/llm/cases.json`) 세트 해시와 같고, 그 목록에 그 단계의 검수 완료 사례가 기준
  (`llm_eval.THRESHOLDS["samples"]`) 이상 있고, 기록의 사례 수도 기준 이상일 때만 인정한다(손으로 쓴 줄이나 작은
  세트로 통과하지 못하게)
- status "pending_baseline": 기준선 전(평가 대기). 사람이 `record-pending --by`로 직접 적는다(에이전트는 실행하지
  않는다). 그 단계에 기준선 기록이 하나라도 생기면 받지 않는다
끝 코드: 통과 0, 실패 1.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness.tools.evalkit.llm_eval import RECORDS, THRESHOLDS, latest, read_records  # noqa: E402
from harness.tools.evalkit.llmprompt import TASKS, prompt_sha256  # noqa: E402

NAMES = {"split": "숏폼 나누기(split_shorts_noted)", "speech": "말 판정(judge_speech)"}
RUN = ("worker/.venv/bin/python -m harness.tools.evalkit.llm_eval run <사례 폴더> <결과 폴더> --auth api_key "
       "--record harness/evalsets/llm/records.jsonl")
PENDING = ("worker/.venv/bin/python -m harness.tools.evalkit.llm_eval record-pending --by \"사람 이름\" --reason \"이유\""
           "(사람이 직접 실행한다. 에이전트는 실행하지 않는다)")
CASES = ROOT / "harness" / "evalsets" / "llm" / "cases.json"


def read_manifest(path: Path = CASES) -> dict:
    """git 사례 목록(llmcase manifest가 쓴다). 없으면 빈 목록."""
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"set_sha256": None, "cases": []}


def evaluated(record: dict, task: str, manifest: dict) -> bool:
    """평가 세트를 실제로 돌린 기록으로 인정하는지: 지금 사례 목록과 같은 세트, 목록과 기록 모두 기준 이상의 사례 수."""
    need = THRESHOLDS["samples"]
    listed = sum(task in (c.get("reviewed") or []) for c in manifest.get("cases") or [])
    cases = record.get("cases")
    return (record.get("status") in ("pass", "baseline") and manifest.get("set_sha256") is not None
            and record.get("set_sha256") == manifest["set_sha256"] and listed >= need
            and isinstance(cases, int) and not isinstance(cases, bool) and cases >= need)


def accepted(records: list[dict], task: str, sha: str, manifest: dict) -> bool:
    mine = [r for r in records if r.get("task") == task and r.get("prompt_sha256") == sha]
    if any(evaluated(r, task, manifest) for r in mine):
        return True
    return latest(records, task, "baseline") is None and any(r.get("status") == "pending_baseline" for r in mine)


def problems(records: list[dict], manifest: dict | None = None, cases_path: Path = CASES) -> list[str]:
    manifest = manifest if manifest is not None else read_manifest(cases_path)
    out = []
    for task in TASKS:
        sha = prompt_sha256(task)
        if accepted(records, task, sha, manifest):
            continue
        has_baseline = latest(records, task, "baseline") is not None
        how = (f"평가 세트를 돌려 기록을 더한다:\n    {RUN}" if has_baseline else
               f"평가 세트를 돌려 기록을 더한다(사례 40개 검수 뒤):\n    {RUN}\n"
               f"  기준선 전이라 아직 세트가 없으면 사람 승인을 받고 평가 대기로 적는다:\n    {PENDING}")
        out.append(f"{NAMES[task]} 프롬프트(sha256 {sha[:12]})의 평가 기록이 없다. 프롬프트·기본 모델·기본 경로를 "
                   f"바꾸면 평가 없이 머지하지 않는다(docs/plans/llm-eval-set.md 4장). 기록은 사례 목록 "
                   f"harness/evalsets/llm/cases.json과 같은 세트(사례 {THRESHOLDS['samples']}개 이상)로 돌린 것만 "
                   f"친다(목록은 llmcase manifest로 갱신).\n  {how}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="프롬프트가 바뀌었는데 평가 기록이 없으면 실패한다")
    ap.add_argument("--records", type=Path, default=RECORDS)
    ap.add_argument("--cases", type=Path, default=CASES, help="사례 목록(세트 해시)")
    args = ap.parse_args(argv)
    found = problems(read_records(args.records), cases_path=args.cases)
    for p in found:
        print(f"실패  {p}", file=sys.stderr)
    if not found:
        print("통과  LLM 프롬프트 해시마다 평가 기록이 있다")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
