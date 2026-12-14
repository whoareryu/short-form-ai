# 운영 보강 묶음 1(알림·백업) 검증

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-14 · 계획: `docs/plans/hardening-2026-12.md`(묶음 1) · 장비: 운영 WSL PC(systemd 255, Docker 29.10.2). 개발 폴더 worktree에서 실행했고 운영 폴더·운영 컨테이너·설치된 단위는 바꾸지 않았다.

## 1. 실패 알림 `scripts/notify.sh`
- `CUTPICK_ALERT_URL` 없이 `notify.sh "시험 제목" $'첫 줄\n둘째 줄'`: 종료 0, 저장소 루트 `alerts.log`에 `2026-12-14T22:09:25+0900	주소 없음	시험 제목	첫 줄 | 둘째 줄`.
- 닫힌 포트(`http://127.0.0.1:9/없음`)로 제목 `@시험 실패`: 종료 0, `alerts.log`에 `전송 실패(plain)` 한 줄(`@`로 시작해도 curl이 파일로 읽지 않는다).
- 로컬 임시 POST 서버(127.0.0.1:18765)로 세 형식, 본문에 따옴표·줄바꿈: 셋 다 200, 종료 0, `alerts.log`에 줄이 늘지 않음.
  - plain: `text/plain; charset=utf-8`, 제목과 내용 그대로
  - discord: `application/json`, `{"content": "CutPick 실패: cutpick-worker.service\n12-14 오류 \"따옴표\"\n둘째 줄"}`
  - slack: `application/json`, `{"text": ...}` 같은 내용
- 알림 단위의 `ExecStart` 명령(`$$` → `$`)을 그대로 bash로 돌림(`cutpick-db-backup.service`): 서버가 제목과 `journalctl -o short-iso` 끝 5줄(그 단위 로그 전부)을 받음. whoareryu는 `adm` 그룹이라 sudo 없이 읽힌다.

## 2. 단위 파일
- 작업자·devlog 서비스 3개·타이머 3개·백업 서비스·타이머·`cutpick-notify@.service`를 한 폴더에 복사해 `systemd-analyze verify --man=no *.service *.timer`: 출력 없음, 종료 0. `cutpick-notify@cutpick-worker.service.service` 인스턴스도 종료 0. 운영 폴더 경로에 대한 경고는 나오지 않았다.
- 실제 실패 → `OnFailure` → 알림, 작업자 시작 제한(5분에 5번)은 단위를 설치하지 않아 돌려 보지 않았다. 작업자는 401이면 `Unauthorized`를 올려 프로세스가 끝나므로(`worker/runner/loop.py`) 시작 제한에 걸린다.

## 3. 마이그레이션 직전 백업 `backend/scripts/start.sh`
- `docker build -t hardening-test-backend:tmp backend`(임시 태그, 끝나고 지움): `pg_dump --version` → `pg_dump (PostgreSQL) 16.16 (Debian 16.16-1.pgdg13+1)`.
- 임시 `postgres:16`(`hardening-test-pg`, 임시 네트워크, 끝나고 지움)에 대해 이미지의 `scripts/start.sh`:
  1. 빈 DB: "적용할 마이그레이션 있음(현재: 없음, head: 9a489c04dc09 (head))" → `pre-migrate-20261214-131354-empty.dump`(848바이트, 호스트 폴더 주인으로 chown됨) → 8개 업그레이드 → uvicorn 시작.
  2. 다시 시작: "적용할 마이그레이션 없음: 9a489c04dc09 (head)", 덤프 없음, uvicorn 시작.
  3. `alembic downgrade -1`(→ 6e2a5e9b1a93) 뒤: `pre-migrate-20261214-131420Z-6e2a5e9b1a93.dump`(12K) → 6e2a5e9b1a93 → 9a489c04dc09 → uvicorn. 덤프 목차에 `TABLE DATA public editing_projects` 있음.
  4. 다시 `downgrade -1`, 덤프 폴더를 읽기 전용으로 마운트: `pg_dump: error: could not open output file ... Read-only file system` → "덤프 실패. 마이그레이션을 적용하지 않고 멈춘다", 컨테이너 종료 코드 1, `alembic current`는 6e2a5e9b1a93 그대로.
- 운영 compose는 `docker compose -f backend/docker-compose.prod.yml config --no-interpolate -q` 통과만 봤다(적용하지 않음).

## 4. 되살리기 `backend/scripts/restore_db.sh`
- 운영 백업 `~/Backups/cutpick-db/app-20261214-124857.dump`(읽기만)를 임시 컨테이너에: 종료 0, `alembic_version 1, auth_sessions 2, editing_jobs 2, editing_projects 1, identity_users 2`.
- 3절 3번 덤프: 종료 0, `alembic_version 1`, 나머지 0.
- `r2:backups/db/app-20261214-124857.dump`(운영 백엔드 컨테이너 안 R2 클라이언트로 받기만): "R2에서 받음 (12K)", 행 수는 로컬 파일과 같음. 임시 파일 남지 않음.
- 없는 파일: "덤프 파일이 없거나 비었다", 종료 1.
- `--into-prod`에 `no` 입력: "멈춤", 종료 1(운영에는 쓰지 않음). `yes` 경로는 돌리지 않았다.
- 매번 `cutpick-restore-check-*` 컨테이너가 남지 않았다.

## 5. 이미지 digest
- `docker image inspect --format '{{index .RepoDigests 0}}'`와 운영 컨테이너 `docker inspect .Image`가 같음: `postgres:16` `ce811508…dc37a`, `cloudflare/cloudflared:latest` `cfe98613…0254`, `containrrr/watchtower:latest` `6dd50763…b038`. compose에 태그@digest로 적었다.
