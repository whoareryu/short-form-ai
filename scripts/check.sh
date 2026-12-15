#!/usr/bin/env bash
# 커밋 전 검사: 문서 그래프, 백엔드 테스트(의존 방향 포함), 작업자·devlog·studio·하네스 테스트, 프론트엔드 타입
set -euo pipefail
cd "$(dirname "$0")/.."

python3 harness/checks/check_star.py
(cd backend && .venv/bin/python -m pytest -q)
(cd worker && .venv/bin/python -m pytest -q)
worker/.venv/bin/python -m pytest -q devlog/tests
worker/.venv/bin/python -m pytest -q studio/tests
worker/.venv/bin/python -m pytest -q harness/tests
(cd frontend && npm run typecheck)
