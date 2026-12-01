#!/usr/bin/env bash
# 개발 서버 실행: 백엔드(8000) + 프론트엔드(3000). Ctrl+C로 끈다.
set -euo pipefail
cd "$(dirname "$0")/.."

trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
(cd backend && exec .venv/bin/uvicorn main:app --reload --port 8000) &
(cd frontend && exec npm run dev -- -p 3000) &
wait
