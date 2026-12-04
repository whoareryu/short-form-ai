# CutPick

허브: [루트 CLAUDE.md](CLAUDE.md)

Claude Code는 이 폴더(루트)에서 실행한다. 하위 폴더에서 실행하면 `.claude/settings.json`의 `.env` 차단이 적용되지 않는다.

1. 준비: `scripts/setup.sh`. 변경을 되돌릴 수 있게 `git init`과 첫 커밋을 권한다(원격 저장소는 필요 없다).
2. `backend/.env`와 `frontend/.env.local`의 값을 프로젝트에 맞게 바꾼다.
3. 정의와 계획: `docs/`에 쓰고 사람이 승인한다.
4. DB: PostgreSQL을 켜고 개발 DB와 테스트 DB(이름이 `_test`로 끝남)를 만든다. DB 없이도 기본 화면과 기본 검사는 동작한다.
5. BC 만들기: `backend/apps/_template`을 복사해 이름을 바꾸고 라우터를 `backend/main.py`에 등록한다.
6. 마이그레이션: `backend/`에서 `.venv/bin/alembic revision --autogenerate -m "설명"`, 내용을 확인한 뒤 `.venv/bin/alembic upgrade head`
7. 실행: `scripts/dev.sh`
8. 검사: `scripts/check.sh`
