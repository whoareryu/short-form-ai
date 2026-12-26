# 배포 확인과 롤백

허브: [루트 CLAUDE.md](../../CLAUDE.md)

운영 PC(`~/srv/short-form`)에서 백엔드를 예전 커밋 이미지로 되돌리는 절차다. 배포 구조는 `docs/ARCHITECTURE.md` 2절, 반영 확인은 `.claude/skills/deploy-check/SKILL.md`. 명령은 모두 사람이 운영 PC에서 실행한다.

## 1. 전제
- CI가 성공한 main 커밋은 `Backend image`가 `ghcr.io/whoareryu/short-form-ai-backend:<커밋 SHA>`를 올리고 `org.opencontainers.image.revision` 라벨에 그 SHA를 적는다. 다만 CI와 이미지 빌드는 동시 실행 그룹이라, 대기 중인 실행은 더 새 커밋에 밀려 취소될 수 있다(그 커밋에는 이미지가 없다). 되돌릴 커밋은 이미지가 있는지 먼저 본다(2절 1). `:latest`는 그 커밋이 그때 main 최신일 때만 붙는다.
- compose의 백엔드 이미지는 `:${BACKEND_TAG:-latest}`다. `backend/.env`에 `BACKEND_TAG=<SHA>`를 두면 그 이미지로 고정되고, `scripts/deploy.sh`도 그 태그를 그대로 써서 새 커밋 이미지로 바꾸지 않는다. 고정하지 않았으면 `deploy.sh`가 main 최신 커밋의 `:<SHA>` 이미지를 받아 `latest`로 붙이고 다시 띄운다(Watchtower는 2026-12-21에 뺐다).
- `deploy.sh`가 PC의 옛 백엔드 이미지를 지워도 GHCR의 SHA 태그는 남아 있어 다시 받을 수 있다.
- 지금 떠 있는 이미지의 커밋: `docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' cutpick-backend-1`

## 2. 되돌리기
아래는 `cd ~/srv/short-form/backend`에서, `dc`는 `docker compose -f docker-compose.prod.yml`이다.

1. **되돌릴 커밋 고르기.** `gh run list --workflow "Backend image" --branch main --limit 10`에서 성공한 커밋을 고르고 이미지가 있는지 본다: `docker manifest inspect ghcr.io/whoareryu/short-form-ai-backend:<SHA> > /dev/null && echo 있음`
2. **자동 배포 잠시 멈추기.** 절차 중에 새 이미지로 바뀌지 않게 한다: `sudo systemctl stop cutpick-autodeploy.timer`. 타이머를 멈춰도 이미 돌고 있는 배포는 끝까지 가므로, `systemctl is-active cutpick-autodeploy`가 `inactive`(또는 `failed`)가 될 때까지 기다린 뒤 다음으로 간다.
3. **마이그레이션 비교.** 예전 코드는 자기보다 새 리비전을 모르므로 DB가 더 앞서 있으면 `start.sh`의 `alembic current`가 실패해 백엔드가 뜨지 않는다.
   - 지금 DB: `dc exec backend alembic current`
   - 되돌릴 이미지: `docker run --rm --network none --entrypoint alembic ghcr.io/whoareryu/short-form-ai-backend:<SHA> heads`
   - 같으면 4로 간다.
   - 다르면 **지금(새) 이미지로** 먼저 내린다. 새 이미지만 그 사이 리비전의 `downgrade()`를 안다. 내리기 전에 `backend/alembic/versions/`에서 그 사이 파일의 `downgrade()`가 무엇을 지우는지 읽는다(열을 지우면 그 값은 사라진다). 마이그레이션 직전 덤프(`~/Backups/cutpick-db/pre-migrate/`)가 있는지 보고, 없으면 `backend/scripts/restore_db.sh`가 읽을 수 있게 먼저 떠 둔다.
     `dc exec backend alembic downgrade <되돌릴 이미지의 head 리비전>` → `dc exec backend alembic current`로 확인
4. **이미지 고정.** `backend/.env`에 `BACKEND_TAG=<SHA>`(전체 40자)를 적고 `dc up -d backend`
5. **확인.** `dc ps`에서 backend가 `healthy`, `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/v1/auth/me`가 401, 1절의 라벨 명령이 `<SHA>`
6. **자동 배포 다시 켜기.** `sudo systemctl start cutpick-autodeploy.timer`. `BACKEND_TAG`로 고정한 동안은 `deploy.sh`가 백엔드를 새 커밋으로 바꾸지 않는다.

## 3. 다시 앞으로
1. 고친 커밋을 main에 머지하고 CI와 `Backend image`가 끝날 때까지 기다린다.
2. `backend/.env`에서 `BACKEND_TAG` 줄을 지우고 `~/srv/short-form/scripts/deploy.sh --wait`. main 최신 `:<SHA>` 이미지로 다시 띄우고, 백엔드가 시작할 때 덤프 뒤 `alembic upgrade head`를 다시 적용한다.
3. 2절 5의 확인을 한다(라벨은 main 최신 SHA).

## 4. 작업자
작업자는 `scripts/deploy.sh`가 main만 받는다. 되돌릴 때는 main에서 문제 커밋을 `git revert`해 머지하고 `scripts/deploy.sh --wait`로 받는다. 운영 폴더에서 다른 커밋으로 `checkout`하지 않는다(`deploy.sh`가 main이 아니면 멈춘다).

## 5. `deploy.sh`가 멈추는 경우
- origin/main 최신 커밋의 CI가 아직이거나 실패했거나, 그 커밋의 이미지가 GHCR에 아직 없으면 아무것도 바꾸지 않고 1로 끝난다. `--wait [분]`(기본 30)으로 기다릴 수 있다.
- 받은 `:<SHA>` 이미지의 라벨이 그 커밋이 아니면 컨테이너를 바꾸지 않고 멈춘다. `BACKEND_TAG`로 고정 중이면 라벨 확인을 건너뛰고 고정한 이미지를 쓴다.
- `gh`가 없거나 로그인이 없으면 멈춘다(`gh auth login`).
