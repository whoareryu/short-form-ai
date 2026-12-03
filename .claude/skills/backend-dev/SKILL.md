---
name: backend-dev
description: 백엔드를 로컬에서 띄우거나 테스트할 때 쓴다. PostgreSQL(docker compose) 기동, 가상환경, 마이그레이션 적용, uvicorn 실행, pytest·scripts/check.sh 실행 절차.
---

# 백엔드 로컬 개발

모든 명령은 저장소 루트 기준이다. 세부 설계는 `docs/design/backend-editing.md`의 "로컬 실행" 절을 따른다.

## 1. DB
```bash
cd backend && docker compose up -d          # postgres:16, DB app + app_test
docker compose ps                            # healthy 확인
```
5432 포트를 다른 컨테이너가 쓰고 있으면 먼저 확인한다: `docker ps --format '{{.Names}} {{.Ports}}'`.

## 2. 가상환경 (처음 한 번)
```bash
cd backend && uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements-dev.txt
```

## 3. 마이그레이션과 서버
```bash
cd backend && .venv/bin/alembic upgrade head
cd backend && .venv/bin/uvicorn main:app --reload --port 8000
```
`backend/.env`는 읽지 않는다(권한 거부). 필요한 키는 `backend/.env.example`을 보고 사람에게 값을 요청한다.

## 4. 검사
- 빠른 검사: `cd backend && .venv/bin/python -m pytest -q tests/pure tests/architecture`
- 작업을 끝내기 전 필수: `./scripts/check.sh` (문서 그래프, 백엔드 전체 테스트, 프론트 타입)
- 테스트 DB 이름은 `_test`로 끝나야 한다. 다른 DB로 돌릴 때: `TEST_DATABASE_URL=postgresql+psycopg://app:change-me@localhost:5432/<name>_test`
