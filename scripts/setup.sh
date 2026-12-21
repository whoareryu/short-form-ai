#!/usr/bin/env bash
# 복사 후 한 번 실행: 환경 파일과 의존성을 준비한다. 이미 있는 환경 파일은 덮어쓰지 않는다.
set -euo pipefail
cd "$(dirname "$0")/.."

# 새로 만드는 환경 파일(비밀 값을 채울 곳)은 이 계정만 읽게 만든다. 이미 있는 파일의 권한은 바꾸지 않는다
(
  umask 077
  [ -f .env ] || cp .env.example .env
  [ -f backend/.env ] || cp backend/.env.example backend/.env
  [ -f frontend/.env.local ] || cp frontend/.env.example frontend/.env.local
)

[ -d backend/.venv ] || python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -q -r backend/requirements-dev.txt
(cd frontend && npm ci)
