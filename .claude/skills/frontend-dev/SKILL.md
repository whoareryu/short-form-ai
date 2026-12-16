---
name: frontend-dev
description: 화면(frontend/)을 로컬에서 띄워 눈으로 확인하거나 타입 검사할 때 쓴다. 운영 컨테이너가 8000을 쓰는 운영 PC(온프레미스 WSL)에서 로컬 백엔드(8001)와 화면(3000)을 함께 띄우는 절차, 로그인 쿠키 주의점.
---

# 화면 로컬 개발

모든 명령은 저장소 루트 기준이다. 화면 흐름은 `docs/design/frontend-screens.md`, 폴더 규칙은 `frontend/CLAUDE.md`.

## 1. 포트
운영 PC(온프레미스 WSL, `docs/ARCHITECTURE.md`)에서는 운영 백엔드 컨테이너가 `127.0.0.1:8000`을 쓴다. 로컬 개발 백엔드는 **8001**로 띄운다(`scripts/dev.sh`는 8000을 쓰므로 운영 컨테이너가 떠 있으면 충돌한다).

## 2. 로컬 백엔드 (8001)
DB와 가상환경 준비는 `backend-dev` 스킬을 따른다. 운영용 값이 든 `backend/.env`를 덮어써서 로컬로 띄운다.
```bash
cd backend && DATABASE_URL=postgresql+psycopg://app:change-me@localhost:5432/app \
  PUBLIC_API_BASE_URL=http://localhost:8001 SESSION_COOKIE_DOMAIN= FRONTEND_BASE_URL=http://localhost:3000 \
  .venv/bin/uvicorn main:app --reload --port 8001
```
- `PUBLIC_API_BASE_URL`이 http이면 쿠키에 Secure가 붙지 않아 로컬 로그인이 된다. https로 두면 로컬 브라우저가 쿠키를 보내지 않는다.
- 구글·카카오 로그인은 제공자 콘솔에 `http://localhost:8001/...` 콜백이 등록돼 있어야 한다. 비밀번호·OAuth 값은 직접 넣지 않고 사람에게 맡긴다.

## 3. 화면 (3000)
```bash
cd frontend && NEXT_PUBLIC_API_BASE=http://localhost:8001 npm run dev -- -p 3000
```
`frontend/.env.local`(git 무시)에 같은 값을 둬도 된다. `NEXT_PUBLIC_` 값은 브라우저에 공개되므로 비밀값을 넣지 않는다.

## 4. 확인
- 타입: `cd frontend && npm run typecheck`
- 눈으로 확인: 브라우저로 `http://localhost:3000`을 열고 바꾼 화면을 넓은 화면·좁은 화면(375px)에서 본다(사이트는 밝은 화면 하나다).
- 디자인 점검은 `web-design-guidelines`, 모양을 바꿀 때는 `frontend-design`·`design-taste-frontend` 스킬.
- 작업을 끝내기 전에는 `./scripts/check.sh`.
- 띄운 서버는 다 쓰면 끈다.
