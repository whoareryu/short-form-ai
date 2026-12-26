---
name: deploy-check
description: main에 푸시한 뒤 운영(백엔드 api.cutpick.co.kr, 화면 cutpick.co.kr)에 반영됐는지 확인할 때, 운영 .env를 바꾼 뒤 재시작이 필요할 때 쓴다. CI·이미지 빌드 확인, 자동 배포(deploy.sh) 반영, 운영 상태 점검 절차.
---

# 배포 확인

배포 구조는 `docs/ARCHITECTURE.md`. main 푸시가 곧 배포다.

## 흐름
1. main 푸시 → GitHub Actions `CI`(`./scripts/check.sh`)
2. CI 성공 → `Backend image`가 GHCR에 커밋 SHA 태그(라벨 `org.opencontainers.image.revision`)로 올리고, 그 커밋이 main 최신이면 `latest`도 붙인다
3. 운영 PC(WSL, `~/srv/short-form`)의 `cutpick-autodeploy.timer`(5분마다)가 `scripts/deploy.sh`로 그 커밋의 `:<SHA>` 이미지를 받아 백엔드를 다시 띄운다(Watchtower는 2026-12-21에 뺐다). 백엔드는 시작할 때 `alembic upgrade head`를 적용한다
4. 화면은 Vercel이 main을 받아 따로 배포한다

## 1. CI와 이미지
```bash
gh run list --branch main --limit 4
gh run watch <run-id>            # 진행 중이면
gh run view <run-id> --log-failed  # 실패하면
```
실패하면 고치고 다시 푸시한다. 검사를 약하게 하거나 건너뛰지 않는다.

## 2. 운영 백엔드
```bash
docker ps --format '{{.Names}} {{.Image}} {{.Status}}' | grep -E 'backend|cloudflared|postgres'
docker logs --since 15m $(docker ps -qf name=backend) 2>&1 | tail -40
curl -s -o /dev/null -w '%{http_code}\n' https://api.cutpick.co.kr/api/v1/auth/me   # 401이면 정상(로그인 안 함)
curl -s -o /dev/null -w '%{http_code}\n' https://api.cutpick.co.kr/docs              # 404면 정상(문서 닫힘)
```
- 새 이미지가 아직 안 떴으면 자동 배포 주기(5분)를 기다리고 `journalctl -u cutpick-autodeploy -n 30`을 본다.
- 마이그레이션 실패는 백엔드 로그 첫 부분에 나온다.

## 3. 운영 `.env`를 바꾼 경우
`deploy.sh`는 새 커밋이 있을 때만 백엔드를 다시 만든다. `.env`만 바꿨으면 사람이 직접 다시 띄운다.
```bash
cd ~/srv/short-form/backend && docker compose -f docker-compose.prod.yml up -d
```
작업자·devlog·studio 코드는 `cutpick-autodeploy.timer`가 5분마다 `scripts/autodeploy.sh` → `scripts/deploy.sh --wait 20`으로 반영한다. 확인: `journalctl -u cutpick-autodeploy -n 30`, 운영 폴더 `git -C ~/srv/short-form log -1`. 실패한 커밋은 `~/.local/state/cutpick-autodeploy-failed`에 남고 다시 시도하지 않으니, 고친 커밋이 머지되면 다시 배포된다. 단위 파일이 바뀌었으면 `deploy.sh`가 알리고 복사·`daemon-reload`는 사람이 한다. 타이머가 꺼져 있으면 예전처럼 사람이 `scripts/deploy.sh --wait`를 돌린다.
떠 있는 이미지의 커밋: `docker inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' cutpick-backend-1`. 되돌리기는 `docs/design/deploy-rollback.md`.
- 운영 컨테이너를 멈추거나 다시 띄우는 명령은 직접 실행하지 않고 사람에게 안내한다.
- `.env` 파일은 읽지 않는다. 값 확인이 필요하면 사람이 직접 보는 명령을 안내한다.

## 4. 화면
```bash
curl -s -o /dev/null -w '%{http_code}\n' https://cutpick.co.kr/
```
로그인·업로드처럼 사람 계정이 필요한 확인은 사람에게 요청한다. 운영 DB에 시험으로 만든 데이터는 확인 뒤 지운다(사람에게 먼저 묻는다).
