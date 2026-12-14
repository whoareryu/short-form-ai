#!/usr/bin/env bash
# 개발 서버 실행: 백엔드(8000) + 프론트엔드(3000). Ctrl+C로 끈다.
set -euo pipefail
cd "$(dirname "$0")/.."

trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
# 개발 서버는 /docs를 연다(설정 기본값은 꺼짐). backend/.env에 적은 값보다 이 환경 변수가 먼저다
(cd backend && EXPOSE_DOCS="${EXPOSE_DOCS:-true}" exec .venv/bin/uvicorn main:app --reload --port 8000) &
(cd frontend && exec npm run dev -- -p 3000) &
wait
