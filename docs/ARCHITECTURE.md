# 아키텍처

허브: [루트 CLAUDE.md](../CLAUDE.md)

CutPick의 구성 요소, 배포, 작업 흐름, 코드 계층을 한곳에 모은다. 엔드포인트·스키마 같은 세부는 `docs/design/`과 `docs/spec/`에 있다.

## 1. 구성 요소

```
[Vercel: Next.js 화면]  cutpick.co.kr
      │ HTTPS (CORS)
      ▼
[Cloudflare Tunnel]  api.cutpick.co.kr
      ▼
[온프레미스 WSL PC: FastAPI 백엔드] ── [PostgreSQL (editing_jobs 테이블 = 작업 큐)]
      ▲
      │ HTTPS 폴링(서비스 토큰): claim → heartbeat → complete | fail
[GPU 작업자 worker/]
      │
      └── presigned URL로 읽기·쓰기 ──> [Cloudflare R2: 원본·분석 JSON·결과 영상]
                                         ▲
브라우저 ── presigned 업로드·다운로드 ────┘
```

- **로그인은 구글·카카오 OAuth와 쿠키 세션이다.** 프로젝트 API는 모두 로그인이 필요하고 소유자만 볼 수 있다.
- **백엔드는 가볍게 둔다.** 프로젝트·작업 생성, 상태 조회, presigned URL 발급만 한다. 오래 걸리는 처리는 작업자가 하고, 화면은 상태를 폴링한다(Cloudflare 응답 제한 약 100초).
- **큐는 Postgres `editing_jobs` 테이블이다.** 작업자는 `FOR UPDATE SKIP LOCKED`로 작업을 받고, 리스를 heartbeat로 연장한다. 리스가 끝나고 시도가 소진되거나, 대기 기한(기본 2시간) 안에 아무도 받지 않으면 claim·조회 때 실패로 정리한다.
- **작업자는 DB에 직접 붙지 않는다.** 백엔드 내부 API(`/api/v1/internal/jobs`)와 R2로만 만난다. 그래서 작업자 PC에 포트를 열 필요가 없다.
- **LLM 단계**는 작업자가 단계마다 이 PC의 로컬 LLM(Ollama, 기본) 또는 `claude -p --bare`(API 키, MCP·도구 없음)로 부른다. 고르는 법은 `docs/design/worker-local-llm.md`, `claude -p` 단계는 `docs/design/worker-llm.md`.
- **서비스 밖의 생산 도구**: `studio/`(커머스 숏폼 생산)와 `devlog/`(개발 일지·홍보 릴스, 인스타 게시·인사이트 보고)는 백엔드·화면과 연결되지 않고 같은 PC에서 손이나 systemd 타이머로 돈다. 둘 다 `worker/.venv`와 worker 모듈을 다시 쓰고 GPU 잠금(`worker/runner/gpu_lock.py`)을 함께 잡는다. 결과 판정은 `harness/checks/`가 하고, 의존 방향은 harness → studio·devlog 한쪽이고, studio는 devlog를 import하지 않는다.

## 2. 배포

| 대상 | 방식 |
| --- | --- |
| 화면 | Vercel이 `main` 푸시마다 `frontend/`를 빌드·배포 |
| 백엔드 | `backend/docker-compose.prod.yml`(postgres, backend, cloudflared). 운영 장비는 온프레미스 WSL PC(`~/srv/short-form`, 2026-12-14 맥에서 옮김). CI가 GHCR에 arm64·amd64 이미지를 올리면 자동 배포(`scripts/deploy.sh`)가 그 커밋의 `:<SHA>` 이미지를 받아 다시 띄우고(Watchtower는 2026-12-21에 뺐다), 백엔드는 시작할 때 `alembic upgrade head`를 적용한다. 작업자·개발 일지·DB 백업은 systemd(`scripts/deploy.sh`) |
| 저장소 | R2 버킷 `cutpick-media`. `projects/` 아래 객체는 14일 뒤 수명 주기 규칙으로 지운다 |
| 검사 | `.github/workflows/ci.yml`이 `scripts/check.sh`를 돌린다(문서 그래프, 백엔드·작업자 테스트, 프론트 타입). `main`은 보호 규칙으로 `check` 통과를 요구하고, PR은 자동 머지(squash)를 걸어 두면 통과할 때 머지되고 브랜치가 지워진다(2026-12-15, 사용자 결정) |
| 작업자·개발 일지·studio | `cutpick-autodeploy.timer`(`scripts/deploy/`)가 5분마다 `scripts/autodeploy.sh`를 돌린다. origin/main이 앞서고 그 커밋의 CI가 성공했으면 `scripts/deploy.sh --wait 20`을 실행한다. 실패한 커밋은 한 번 알리고 다시 시도하지 않는다. CI·이미지가 아직이면(`deploy.sh` 종료 코드 75) 실패로 적지 않고 다음 주기에 다시 본다. 운영 폴더가 최신이어도 backend 컨테이너의 revision 라벨이 다르면(`BACKEND_TAG` 고정이 아닐 때) 다시 배포한다 |

운영 절차(WSL PC, `~/srv/short-form`):
- **갱신은 `scripts/deploy.sh`로만 한다.** 자동 배포 타이머도 이 스크립트를 부른다. 다른 예약 단위는 `git pull`을 하지 않는다. 작업자 재시작 한 명령만 `scripts/deploy/cutpick-autodeploy.sudoers`로 비밀번호 없이 허용한다. 단위 파일이 설치본과 다르면 `deploy.sh`가 알리고, 복사와 `daemon-reload`는 사람이 한다.
- **배포 확인과 롤백**: CI는 이미지에 `:<커밋 SHA>` 태그와 `org.opencontainers.image.revision` 라벨을 붙이고, `:latest`는 그 커밋이 main 최신일 때만 붙인다. `deploy.sh`는 바꾸기 전에 origin/main 최신 커밋의 CI 성공과 그 이미지를 확인하고, 아니면 아무것도 바꾸지 않는다(`--wait [분]`). 백엔드 이미지는 `BACKEND_TAG`(비우면 `latest`)로 고정할 수 있고, 되돌리기 절차는 `docs/design/deploy-rollback.md`. 고정하지 않았으면 `deploy.sh`가 `:<SHA>` 이미지를 받아 라벨을 확인하고 `latest`로 붙여 backend를 다시 만들고 옛 이미지를 지운다. backend에 `/health` healthcheck, 배포 실패는 `cutpick-autodeploy`의 `OnFailure` 알림으로 온다.
- **실패 알림**: 작업자·devlog·DB 백업 단위가 실패하면 `OnFailure`로 `cutpick-notify@<단위>.service`(`scripts/deploy/`)가 `scripts/notify.sh`로 단위 이름과 로그 끝 20줄을 보낸다. 주소는 `~/srv/short-form/alerts.env`(`alerts.env.example` 참고, git 무시)의 `CUTPICK_ALERT_URL`·`CUTPICK_ALERT_FORMAT`(plain·discord·slack). 비어 있거나 보내지 못하면 `~/srv/short-form/alerts.log`에 남는다. 작업자는 5분에 5번 넘게 죽으면 재시작을 멈추고 실패로 남는다. 운영 작업자는 `CUTPICK_REQUIRE_GPU=1`이라 CUDA가 안 보이면 시작에서 실패한다(조용히 CPU로 돌지 않는다).
- **마이그레이션 직전 백업**: 백엔드 컨테이너는 `backend/scripts/start.sh`로 시작한다. 적용할 마이그레이션이 있으면 `~/Backups/cutpick-db/pre-migrate/pre-migrate-<UTC 시각>-<이전 리비전>.dump`를 먼저 뜨고, 덤프가 실패하면 업그레이드하지 않고 멈춘다(자동으로 지우지 않는다).
- **DB 백업**: `cutpick-db-backup.timer`(`backend/deploy/`, 매일 04:30)가 `backend/scripts/backup_db.sh`를 돌린다. 덤프는 age 공개키(`BACKUP_AGE_RECIPIENT`, `backend/.env`)로 암호화해 `~/Backups/cutpick-db/app-<시각>.dump.age`(최근 14개)와 R2 `backups/db/`에 두고 평문은 남기지 않는다. 수신자가 비었거나 `age`가 없으면 평문을 로컬에만 남기고 R2에는 올리지 않으며 `scripts/notify.sh`로 경고한다(백업은 멈추지 않는다). 올린 뒤 R2 `backups/db/`에서 30일 지난 것을 `scripts.prune_r2_backups`가 지운다(버킷 수명 주기 규칙 `expire-db-backups`, `backend/scripts/setup_r2_bucket.py`로도 같은 기준을 걸 수 있다). 처음 한 번(사람): `sudo apt install age`(또는 github.com/FiloSottile/age 정적 바이너리), 개인키는 PC 밖에서 `age-keygen -o ~/cutpick-backup.key`로 만들어 보관하고, 출력된 공개키(`age1...`)만 `backend/.env`의 `BACKUP_AGE_RECIPIENT`에 넣는다.
- **되살리기**: `backend/scripts/restore_db.sh [--identity <개인키>] <파일 | r2:backups/db/<이름>>`는 운영 compose와 같은 postgres 이미지의 임시 컨테이너에 되살려 표마다 행 수를 찍고 지운다. `.age`는 개인키(`--identity` 또는 `AGE_IDENTITY_FILE`)로 풀고, 평문 `.dump`도 그대로 받는다. 운영에 되살릴 때만 백엔드를 멈추고 `--into-prod`(확인 질문 뒤 `pg_restore --clean --if-exists`).
- **주간 복원 검사**: `cutpick-db-restore-check.timer`(`backend/deploy/`, 일요일 05:30)가 `backend/scripts/restore_check.sh`로 가장 최근 `.dump.age`를 임시 컨테이너에 되살려 주요 표(`alembic_version` 1줄, `identity_users`·`editing_projects`·`editing_jobs`·`auth_sessions`)를 확인한다. 개인키 경로(`AGE_IDENTITY_FILE`)가 없거나 읽을 수 없으면 건너뛰고 알린다. 개인키를 PC 밖에만 두면 자동 검사는 늘 건너뛰므로, 그때는 키를 잠깐 가져와 `AGE_IDENTITY_FILE=<키> backend/scripts/restore_check.sh`로 손으로 돌린다.
- **이미지 고정**: `postgres`·`cloudflared`는 `태그@digest`로 고정한다. 백엔드만 `deploy.sh`가 main 최신 커밋(또는 `BACKEND_TAG`)을 따라간다.

## 3. 작업 흐름

프로젝트 상태: `awaiting_upload → uploaded → preprocessing → awaiting_protagonist → analyzing → awaiting_transcript_review(음성만) → planning → rendering → done | failed`

- 상태 전이는 도메인 엔티티 메서드로만 일어난다.
- 사용자 대기 단계(주인공 선택, 자막 검토)는 화면이 요청을 보내야 다음 작업이 큐에 들어간다.
- 실패하면 사용자는 실패한 단계부터 다시 시도할 수 있다(프로젝트당 3번). 훅 제목 고침(재렌더)이 실패하면 failed가 아니라 예전 결과 그대로 done으로 돌아간다.
- 작업자가 내는 편집 결정서(EDL)는 AI 단계가 만들고 렌더러가 읽기만 한다. 계약은 `docs/spec/edl.schema.json`, `docs/spec/editing-worker-contract.md`.

## 4. 백엔드 계층

BC(bounded context)마다 `domain → app → adapter` 계층을 두고, `dependencies`가 조립한다. 지금 BC는 `editing`(프로젝트·작업), `identity`(사용자·로그인), `admin`(관리자 대시보드, 읽기 전용), `instagram`(인스타 웹훅 자동 응답, 설계 `docs/design/instagram-autoreply.md`) 넷이다. 로그인 세션은 두 BC가 함께 쓰므로 `core`(`grid_zion_session_manager.py`)에 있고, editing은 `CurrentUserIdDep`로 사용자 ID만 받는다. 설계는 `docs/design/identity-auth.md`.

| 위치 | import할 수 있는 것 |
| --- | --- |
| `domain` | 표준 라이브러리, 자기 `domain` |
| `app` | 표준 라이브러리, pydantic, 자기 `domain`·`app`. `ports`는 `use_cases`를 모른다 |
| `adapter/inbound` | DB 라이브러리를 뺀 외부 라이브러리, 자기 `ports/input`·`dtos`·`dependencies`·`domain/errors.py` |
| `adapter/outbound` | 웹 프레임워크를 뺀 외부 라이브러리, `core`, 자기 `ports/output`·`dtos`·`domain` |
| `dependencies` | 외부 라이브러리, 자기 BC 전체(`adapter/inbound` 제외), `core` |
| `core` | 외부 라이브러리. `apps`는 모른다 |

- 이 표는 `backend/tests/architecture`가 검사한다.
- inbound가 쓰는 core의 HTTP 도구(로그인 사용자 `CurrentUserIdDep`, 세션 쿠키 함수)는 자기 BC의 `dependencies`가 다시 내보낸 것으로만 쓴다(결정 2026-12-08). inbound가 `core`를 직접 import하지 않으므로 무엇을 꺼내 쓰는지가 `dependencies` 한 곳에 모인다. 다시 내보내는 것은 HTTP 도구에 한하고, 설정값·DB 세션은 provider 함수로만 넘긴다.
- HTTP 인증 검사(헤더 읽기, 401)는 inbound에 둔다(`require_worker_token`은 `adapter/inbound/api/v1/worker_auth.py`). `dependencies`는 비교할 값만 준다.
- **트랜잭션**: 요청 하나가 트랜잭션 하나다. `core`의 `get_session`이 commit과 rollback을 맡고, repository와 유스케이스는 commit하지 않는다.
- **경계 변환**: `mappers`는 schema ↔ dto, `orm_mappers`는 entity ↔ ORM, 유스케이스는 entity ↔ dto를 맡는다. 도메인 오류는 `domain/errors.py`에 두고 HTTP 상태로 바꾸는 일은 `adapter/inbound`가 한다.
- **설계 규칙**
  - Entity의 상태는 자기 메서드로만 바꾸고, 불변 조건은 Entity가 지킨다.
  - Aggregate는 루트로만 접근한다. repository는 루트마다 하나이고, 다른 Aggregate는 ID로 참조한다.
  - port는 ABC와 `@abstractmethod`로 쓰고, 유스케이스는 구현이 아닌 port를 생성자로 받는다. port는 유스케이스가 쓰는 만큼 작게 나눈다.
  - 구현마다 달라지는 동작은 타입 분기가 아니라 구현 교체로 푼다.
  - 상속은 port와 ORM Base에만 쓰고, 재사용은 조합으로 한다.
  - BC끼리는 import하지 않고 ID로만 참조한다. 다른 BC의 데이터는 자기 `ports/output`으로 선언하고 HTTP나 이벤트 어댑터로 구현한다.
    - 예외(결정 2026-12-16): 읽기 전용 관리 BC `admin`만 다른 BC의 테이블을 테이블 이름으로 읽는 SQL 어댑터로 구현한다(다른 BC의 코드는 import하지 않고 쓰지 않는다). 설계는 `docs/design/admin-dashboard.md` 6.1.

## 5. 화면과 작업자의 경계

- **화면**(`frontend/`)은 백엔드와 HTTP와 `frontend/contracts/` 타입으로만 만난다. 화면은 프로젝트 `status`로 보여 줄 화면을 고른다(`frontend/lib/flow.ts`의 `screenOf`).
- **작업자**(`worker/`)는 `backend/` 코드를 import하지 않는다. 의존성·가상환경·테스트를 따로 둔다.
- **계약은 손으로 맞춘다.** `docs/spec/`의 스키마가 원본이고, 백엔드 pydantic, `frontend/contracts/`, 작업자가 각각 맞춘다. 바꿀 때는 세 곳을 함께 고친다.

## 6. 구조도 그림

- 런타임 구조도는 `docs/architecture/runtime.html`(브라우저로 연다, 밝은·어두운 테마, 확대, 이미지·SVG 내보내기)이고 원본 데이터는 `docs/architecture/runtime.architecture.json`이다. 노드마다 근거 코드 경로·줄이 붙어 있다. 그린 시점의 커밋은 `meta.repository.revision`.
- 도구는 아키파이(`https://github.com/tt-a1i/archify`, Apache-2.0)다. 저장소에 넣지 않고 PC마다 `scripts/install-archify.sh`로 고정한 커밋을 `.claude/skills/archify/`에 설치한다(git 무시). 원본 페이지 제안 기능은 `.claude/rules/archify.md`로 끈다(요청할 때만 만든다).
- 구조가 바뀌면 원본 데이터를 고치고 다시 만든다(저장소 루트에서, Chrome 필요). 네 가지 검사(형식, 결과물, 엄격 검사, 실제 브라우저)를 모두 통과해야 한다. 노드가 많아 `standard` 품질로 그린다.

```bash
export ARCHIFY_UPDATE_CHECK_DISABLED=1 ARCHIFY_CHROME=~/.cache/ms-playwright/chromium-1259/chrome-linux64/chrome
node .claude/skills/archify/bin/archify.mjs finalize architecture docs/architecture/runtime.architecture.json \
  docs/architecture/runtime.html --repo-root . --quality standard --out-dir .archify/review --json
```
