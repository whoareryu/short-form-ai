---
name: db-migration
description: ORM 모델을 바꾼 뒤 alembic 마이그레이션을 만들고 검증할 때 쓴다. 개발 DB를 건드리지 않는 autogenerate, 데이터 이전, upgrade/downgrade 확인 절차.
---

# DB 마이그레이션

1. ORM은 `backend/apps/<bc>/adapter/outbound/orms/`에만 둔다. `alembic/env.py`가 자동으로 찾는다.
2. 테스트 DB 기준으로 autogenerate 한다(개발 DB `app`을 건드리지 않음):
   ```bash
   cd backend && DATABASE_URL=postgresql+psycopg://app:change-me@localhost:5432/app_test \
     .venv/bin/alembic revision --autogenerate -m "<설명>"
   ```
3. 생성된 파일을 반드시 읽고 고친다.
   - NOT NULL 컬럼 추가: nullable로 추가 → 값 채우기 → NOT NULL로 변경.
   - 컬럼 이름 변경은 drop/add로 나오므로 데이터 이전 SQL을 직접 쓴다.
   - JSONB, `DateTime(timezone=True)`, 인덱스가 의도대로인지 확인.
4. 검증(같은 app_test URL로): `upgrade head` → `downgrade -1` → `upgrade head`, 그리고 `alembic check`(모델과 차이 없음).
5. `./scripts/check.sh` — conftest가 마이그레이션 적용 후 `command.check`로 모델 일치를 다시 확인한다.
6. 이미 커밋된 마이그레이션 파일은 고치지 않는다(훅이 막는다). 변경은 새 리비전으로.
