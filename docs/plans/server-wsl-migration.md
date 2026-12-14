# 서버 이전: 맥북 → WSL 데스크탑

허브: [루트 CLAUDE.md](../../CLAUDE.md)

운영 서버 전체(백엔드 묶음, GPU 작업자, 예약 작업)를 맥북에서 데스크탑(WSL Ubuntu 24.04, RTX 5060 Ti 16GB)으로 옮긴다. 개발은 `~/projects/short-form`(VS Code 원격), 운영은 `~/srv/short-form`. 사용자 승인 2026-12-12.

## 1. 결정 (2026-12-12 사용자)
1. Docker: Docker Desktop 연동을 끄고 WSL 안 docker-ce. 엔진은 systemd로 켜지고, 컨테이너는 compose `restart: unless-stopped`로 다시 뜬다.
2. ffmpeg 8 정적 빌드(BtbN, NVENC 포함)를 `~/.local/opt`에 두고 `~/.local/bin`에 연결. apt 6.x는 HDR→SDR을 못 한다.
3. 운영 작업자 LLM은 `CUTPICK_LLM_AUTH=api_key`. `ANTHROPIC_API_KEY`는 사용자가 넣는다. devlog는 내 Claude 로그인 그대로.
4. devlog 서비스는 `ExecStartPre=-/usr/bin/git pull --ff-only`(실패해도 게시). 그날 커밋을 운영 폴더 git 기록으로 센다(`devlog/sources.py`). → 2026-12-14 뺐다: 운영 폴더 갱신은 `scripts/deploy.sh`로만 한다(검사 없는 코드가 예약 작업으로 운영에 들어오지 않게).
5. DB 백업은 로컬 14개 + R2 `backups/db/`(수명 주기 30일, `backend/scripts/setup_r2_bucket.py`).
- Windows 자동 로그인과 로그인 시 WSL을 켜는 작업(KeepWSL)은 사용자가 이미 설정했다. `.wslconfig`의 `vmIdleTimeout=-1`.

## 2. 파일
| 파일 | 내용 |
| --- | --- |
| `worker/deploy/cutpick-worker.service` | 상시 작업자. PATH(`~/.local/bin`: claude·ffmpeg 8), `LD_LIBRARY_PATH`(venv 안 cuBLAS·cuDNN) |
| `devlog/deploy/cutpick-devlog-{post,beforeafter,daily}.{service,timer}` | 19:00, 12:00, 23:55 (launchd plist와 같은 명령) |
| `backend/deploy/cutpick-db-backup.{service,timer}` | 04:30 `backend/scripts/backup_db.sh` |
| `scripts/deploy/cutpick-notify@.service` | 위 서비스들이 실패하면 `OnFailure`로 알림(2026-12-14 추가, `docs/ARCHITECTURE.md` 2절) |
| `scripts/deploy.sh` | pull → 작업자 의존성 → 떠 있는 compose 묶음만 pull·up → 단위 파일 차이 알림 → 작업자 try-restart → 점검 |

## 3. 사전 준비 (맥은 그대로 운영)
- [x] ffmpeg 8.1.4(BtbN `latest` 2026-12-12, sha256 `d0ce599a…`), Node 24.24.0을 `~/.local`에
- [x] `~/srv/short-form` clone, `worker/.venv`(`requirements-gpu.txt`, `--excludes`), 모델·스티커·음악(`worker/assets`, `devlog/music`) 복사
- [x] 개발 폴더 `backend/.venv`, `frontend` `npm ci`
- [x] Docker Desktop 연동·자동 시작 끄기(사람) → docker-ce 29.10.2·Compose v5.8.1 설치, 엔진 enabled, 단위 파일 `/etc/systemd/system` 복사(모두 disabled). Desktop 연동을 끄면 `~/.docker/config.json`의 `credsStore`도 같이 지워진다
- WSL을 `wsl --shutdown`으로 끈 뒤에는 PowerShell `schtasks /run /tn KeepWSL`로 다시 켠다
- [x] 이 변경을 main에 머지(#2) → `~/srv/short-form`에서 `git pull`
- [x] 운영 `worker/.env`: `.env.example`에서 만들고 `CUTPICK_LLM_AUTH=api_key`, `ANTHROPIC_API_KEY`, `WORKER_TOKEN`(운영 백엔드 값)
- 하지 않는다: CutPick 서비스·타이머 enable, 게시 명령, compose 묶음·터널 실행

## 4. 전환 당일
시점: 19:00 게시가 끝난 뒤 23:55 전, 또는 04:30 백업 뒤 12:00 전.
1. 맥 예약 작업 끄기: `launchctl bootout gui/$(id -u)/com.cutpick.<이름>`(devlog, devlog-post, devlog-beforeafter, db-backup) → `~/Library/LaunchAgents/`의 plist를 다른 폴더로 옮김(그대로 두면 다음 로그인에 다시 켜진다) → `launchctl list | grep cutpick`이 비고 `pgrep -f devlog`가 없는지.
2. 상태 복사(맥 → `~/srv/short-form`, rsync): `devlog/out/`(posts.json, 날짜 폴더, queue, beforeafter), `devlog/state/`, `devlog/.env`, `worker/out/screens`, `worker/out/*/shorts`, `backend/.env`(운영 값). `posts.json` 마지막 기록이 맥과 같은지.
3. DB: 맥 `docker compose -f docker-compose.prod.yml stop backend` → `backend/scripts/backup_db.sh`(R2 업로드 줄은 맥에 새 스크립트가 있을 때만) → 덤프 복사 → 이 PC `up -d postgres` → `docker exec -i cutpick-postgres-1 pg_restore -U app -d app --clean --if-exists < <파일>` → `editing_projects` 행 수 비교.
4. 터널: 맥 `docker compose -f docker-compose.prod.yml down`(볼륨 유지)을 먼저, 그다음 이 PC `up -d`. `https://api.cutpick.co.kr/api/v1/auth/me`가 401. 맥 작업자가 운영에 붙어 있으면 멈춘다.
5. R2 수명 주기 적용: `backend/scripts/setup_r2_bucket.py --dry-run`으로 확인 뒤 실행(백엔드 venv와 운영 `backend/.env` 필요).
6. 켜기: `sudo systemctl enable --now cutpick-worker cutpick-devlog-{post,beforeafter,daily}.timer cutpick-db-backup.timer` → `systemctl list-timers 'cutpick-*'`. 백업 한 번 손으로(`sudo systemctl start cutpick-db-backup`)와 R2 객체 확인.
7. 다음 12:00, 19:00 게시가 한 번씩만 되는지 journald와 `posts.json`으로 본다.
8. 맥 `pgdata` 볼륨과 plist는 1주일 보관(되돌리기는 역순, 한 번에 한쪽만 켠다).

## 5. 전환 뒤 정리
- [x] 맥 plist(`*/deploy/com.cutpick.*.plist`) 지우기, `docs/ARCHITECTURE.md`의 "Mac 온프레미스", `docs/design/devlog-shorts.md`의 로그 경로, `deploy-check` 스킬의 맥 문구 고치기(2026-12-14, 예정보다 당김)
- [ ] 맥 쪽(사람): `~/Library/LaunchAgents-disabled/com.cutpick.*.plist` 지우기, 운영 compose 묶음 볼륨(`pgdata`) 지우기
- `worker/render/compose.py`의 `THREADS = "4"`(맥 부담 한도)는 측정 뒤 정한다.
