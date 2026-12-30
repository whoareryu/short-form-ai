#!/usr/bin/env bash
# LLM 단계 평가 세트 주 1회 실행(숏폼 나누기·말 판정). 사용자 타이머 cutpick-llm-eval-weekly.timer가 매주 일 04:00(한국)에 부른다.
# 바꾼 것이 없어도 돌린다: sonnet 같은 별칭이 가리키는 모델이 바뀌면 결과가 달라질 수 있어서다(docs/plans/llm-eval-set.md 4.1).
# 구독 로그인으로 부른다(사용자 결정 2026-12-31, API 비용 없음). 손님 동의 사례가 섞여 있으면 실행기가 거절한다.
# 운영 폴더(~/srv/short-form)에서 돌리고 결과·기록은 저장소 밖(<평가 폴더>/runs/<날짜>/, <평가 폴더>/weekly-records.jsonl)에 둔다.
# git의 평가 기록(harness/evalsets/llm/records.jsonl)은 프롬프트 변경 PR에서만 더한다.
set -euo pipefail
DIR="${CUTPICK_LLM_EVAL_REPO:-$HOME/srv/short-form}"
ROOT="${CUTPICK_LLM_EVAL_DIR:-$HOME/cutpick-eval/llm}"
CASES="$ROOT/cases"
if ! compgen -G "$CASES/*.json" >/dev/null; then
  echo "사례가 없어 건너뛴다: $CASES (계획 6장 4단계 뒤에 돈다)"
  exit 0
fi
OUT="$ROOT/runs/$(TZ=Asia/Seoul date +%Y%m%d)"
cd "$DIR"
exec worker/.venv/bin/python -m harness.tools.evalkit.llm_eval run "$CASES" "$OUT" --auth login \
  --record "$ROOT/weekly-records.jsonl" "$@"
