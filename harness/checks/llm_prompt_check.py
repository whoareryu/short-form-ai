"""프롬프트 해시 검사: 숏폼 나누기·말 판정 프롬프트가 바뀌었는데 그 해시의 평가 기록이 없으면 실패한다.
계획 docs/plans/llm-eval-set.md 4.5(사용자 결정 2026-12-31: 켠다). `scripts/check.sh`가 돌린다.

    worker/.venv/bin/python -m harness.checks.llm_prompt_check [--records harness/evalsets/llm/records.jsonl]

단계마다 지금 프롬프트 sha256(`harness/tools/evalkit/llmprompt.py`)과 같은 해시의 기록이 있어야 통과다.
- status "pass" 또는 "baseline": 평가 세트를 돌려 통과한 기록(llm_eval run/score --record가 쓴다)
- status "pending_baseline": 기준선 전(평가 대기). 그 단계에 기준선 기록이 하나라도 생기면 받지 않는다
끝 코드: 통과 0, 실패 1.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness.tools.evalkit.llm_eval import RECORDS, latest, read_records  # noqa: E402
from harness.tools.evalkit.llmprompt import TASKS, prompt_sha256  # noqa: E402

NAMES = {"split": "숏폼 나누기(split_shorts_noted)", "speech": "말 판정(judge_speech)"}
RUN = ("worker/.venv/bin/python -m harness.tools.evalkit.llm_eval run <사례 폴더> <결과 폴더> --auth api_key "
       "--record harness/evalsets/llm/records.jsonl")
PENDING = ("worker/.venv/bin/python -m harness.tools.evalkit.llm_eval record-pending --reason \"승인한 사람과 이유\"")


def accepted(records: list[dict], task: str, sha: str) -> bool:
    mine = [r for r in records if r.get("task") == task and r.get("prompt_sha256") == sha]
    if any(r.get("status") in ("pass", "baseline") for r in mine):
        return True
    return latest(records, task, "baseline") is None and any(r.get("status") == "pending_baseline" for r in mine)


def problems(records: list[dict]) -> list[str]:
    out = []
    for task in TASKS:
        sha = prompt_sha256(task)
        if accepted(records, task, sha):
            continue
        has_baseline = latest(records, task, "baseline") is not None
        how = (f"평가 세트를 돌려 기록을 더한다:\n    {RUN}" if has_baseline else
               f"평가 세트를 돌려 기록을 더한다(사례 40개 검수 뒤):\n    {RUN}\n"
               f"  기준선 전이라 아직 세트가 없으면 사람 승인을 받고 평가 대기로 적는다:\n    {PENDING}")
        out.append(f"{NAMES[task]} 프롬프트(sha256 {sha[:12]})의 평가 기록이 없다. 프롬프트·기본 모델·기본 경로를 "
                   f"바꾸면 평가 없이 머지하지 않는다(docs/plans/llm-eval-set.md 4장).\n  {how}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="프롬프트가 바뀌었는데 평가 기록이 없으면 실패한다")
    ap.add_argument("--records", type=Path, default=RECORDS)
    args = ap.parse_args(argv)
    found = problems(read_records(args.records))
    for p in found:
        print(f"실패  {p}", file=sys.stderr)
    if not found:
        print("통과  LLM 프롬프트 해시마다 평가 기록이 있다")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
