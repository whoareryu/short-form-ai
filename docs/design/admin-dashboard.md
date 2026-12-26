# 설계: 관리자 대시보드(admin BC)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: **승인됨**(2026-12-16, 사용자, 추천안 그대로). 7장의 11개 모두 추천안으로 정했다. 감사 로그 2년은 법률 확인이 필요하다. 구현은 6.6 순서로 PR을 나눈다(PR 1 관리자 판정부터). PR 2(고객 정보)에 인사이트 화면(3장 중 이미 있는 데이터)과 주간 보고 볼륨을 앞당겨 넣었다. 구현하며 정한 세부는 각 절의 "구현(PR 2)" 줄에 적었다.

요청(사용자, 2026-12-16): "지금 허가해 둔 메일 주소로 로그인하면 관리자 대시보드를 볼 수 있게 해 줘. 고객 정보, 인사이트 정보, 홈페이지 방문 로그를 확인하고, 부적절한 접근이 있는지 감지해서 보여 주는 창도 만들어 줘."

근거로 읽은 것: `docs/ARCHITECTURE.md` 4절, `docs/design/identity-auth.md` 10절(허용 목록, PR #38), `backend/core/matrix/grid_zion_session_manager.py`(`current_user_id`, `AccessRestricted`), `backend/core/matrix/grid_sentinel_http_manager.py`, ORM 세 개(`identity_users`, `editing_projects`, `editing_jobs`)와 `auth_sessions`, `backend/docker-compose.prod.yml`, `docs/design/devlog-insights-report.md` 8절(3B 주간 JSON), `docs/design/worker-llm.md`(비용 봉투), PR #27(개인정보처리방침 초안, **닫힘·머지 안 됨**).

## 0. 한 줄 요약
- 관리자는 새 설정 `ADMIN_EMAILS`로 정하고, 모든 관리자 API가 서버에서 검사한다(화면 숨김은 보조).
- 새 BC `backend/apps/admin`이 고객·인사이트·방문 로그·감지 결과를 **읽기 전용**으로 보여 준다. 새 테이블은 요청 로그(`access_logs`)와 관리자 감사 로그(`admin_audit_logs`) 둘이다.
- 감지는 숫자 규칙 6개(LLM 없음)로 **감지와 표시만** 한다. 차단은 사람이 Cloudflare 규칙으로 한다.

## 1. 관리자 판정

### 1.1 무엇으로 관리자를 정하나
| 안 | 내용 | 좋은 점 | 문제 |
| --- | --- | --- | --- |
| A. `ALLOWED_EMAILS` 그대로 | 허용 목록 = 관리자 | 설정 하나 | 개발 제한을 풀면(값 비움) 목록이 비어 "모두 관리자" 또는 "아무도 아님" 중 하나로 바뀐다. 초대 사용자를 늘리면 그들도 고객 정보를 본다 |
| **B. 별도 `ADMIN_EMAILS`(추천)** | `Settings.admin_emails`, 쉼표 목록, 대소문자·공백 무시. 처음 값은 지금 `ALLOWED_EMAILS`와 같게 운영 `backend/.env`에 넣는다 | 개발 제한과 관리자 권한이 따로 움직인다. 지금 코드의 `allowed_email_set` 방식을 그대로 복사하면 된다 | 운영 `.env`에 값 하나 더 |
| C. DB `identity_users.role` 열 | 관리자 표시를 행에 저장 | 재시작 없이 바꿈 | 역할을 바꾸는 화면·API·마이그레이션이 필요하고, 첫 관리자를 정하는 방법이 또 필요하다. 관리자가 1~2명인 지금은 과하다 |

추천 B의 규칙:
- **비어 있으면 아무도 관리자가 아니다**(`ALLOWED_EMAILS`와 반대). 비워 두면 열리는 것이 아니라 닫힌다. 테스트 기본값도 빈 값.
- 비교는 세션 사용자의 `identity_users.email`(제공자가 확인한 이메일만 저장된다, `identity-auth.md` 10절)로 한다. 같은 이메일이어도 제공자가 다르면 다른 사용자지만 둘 다 이메일이 같으면 둘 다 관리자다. 이메일이 없는 계정은 관리자가 아니다.
- `ALLOWED_EMAILS`가 있으면 관리자도 그 목록 안이어야 한다(`current_user_id`가 먼저 403을 낸다). 두 값이 어긋나 관리자가 못 들어오는 일을 막으려고 시작 시 "관리자 이메일이 허용 목록 밖"이면 경고 로그를 남긴다(오류로 멈추지 않는다).

### 1.2 서버 쪽 검사
- core에 `current_admin_id`(`CurrentAdminIdDep`)를 둔다. `current_user_id`를 거친 뒤(401·403 `access_restricted` 그대로) `ADMIN_EMAILS`에 없으면 `AdminOnly`를 낸다. 위치는 세션 매니저 옆(`grid_zion_session_manager.py`)이고, 이메일은 지금처럼 테이블 이름(`_users`)으로 읽는다. admin BC의 inbound는 `admin/dependencies`가 다시 내보낸 것을 쓴다(ARCHITECTURE 4절 결정 2026-12-08).
- `/api/v1/admin/*`의 **모든** 라우트는 라우터 단위 `dependencies=[Depends(current_admin_id)]`로 건다. 라우트마다 거는 방식은 하나를 빼먹을 수 있어 쓰지 않는다. 통과 조건 6.5의 테스트가 "라우터에 등록된 모든 admin 경로"를 돌며 확인한다.
- 화면은 `/admin`에서 `GET /api/v1/admin/me`를 먼저 부르고 403이면 일반 "찾을 수 없어요" 안내만 보여 관리자 화면이 있다는 사실을 드러내지 않는다(2026-12-27 바꿈, 그 전에는 "관리자만 볼 수 있는 화면" 안내). 로그인하지 않았으면 관리자 API를 부르지 않고 같은 안내를 보인다. 들어가는 길은 닉네임 메뉴의 [대시보드] 하나로, `GET /api/v1/auth/me`의 `is_admin`이 참일 때만 보인다. 이것은 편의일 뿐 보호가 아니다.

### 1.3 403 처리
- 응답: 403 `{"error": "admin_only", "detail": "..."}`. `access_restricted`(개발 제한)와 이름을 나눠 화면이 로그인 안내로 보내지 않게 한다(`lib/api.ts`는 `access_restricted`만 로그인 안내로 보낸다).
- 404로 숨기는 안(관리자 경로 존재 자체를 숨김)도 있으나, 경로 이름은 화면 번들에 이미 드러나므로 얻는 것이 적고, 감지 규칙 R5가 403을 세기 쉽다. 추천은 403(7장 2번).

### 1.4 감사 로그
`admin_audit_logs`에 관리자가 한 일을 남긴다. 남기는 것:
- 관리자 API 호출 전부(경로, 질의 문자열에서 정해 둔 키만, 응답 상태).
- 이메일 원문 보기(`reveal`)는 대상 사용자 ID와 사유(선택 입력 1~100자)를 함께.
- 관리자 403(`admin_only`)도 같은 표에 `outcome=denied`로 남는다(감지 R5의 원천).
열: `id`, `at`, `actor_user_id`(uuid, 거절이면 그 사용자), `action`(`view`·`reveal_email`·`denied`), `target`(문자열, 예 `user:<uuid>`), `path`, `status`, `reason`, `ip_hash`. 행을 고치거나 지우는 API는 두지 않는다. 보관 기간은 2.4.
- 기록 방식(PR 1): admin BC의 미들웨어가 `/api/v1/admin` 응답을 내보내기 **전에** 따로 연 트랜잭션으로 한 줄을 commit한다. 거절은 요청 트랜잭션이 롤백되어 같은 세션에 넣으면 사라지기 때문이다. 기록이 실패하면 응답은 500이 된다(기록 없는 조회가 없다). 판정 전에 끝난 요청(401, `access_restricted`)은 사용자가 없어 남기지 않고, 방문 로그(4장)와 R5가 센다. `ip_hash`는 PR 3부터 방문 로그와 같은 HMAC 해시로 채운다.

## 2. 고객 정보 화면

### 2.1 실제로 있는 필드만
`identity_users`: `id`, `provider`(`google`·`kakao`), `email`(없을 수 있음), `name`, `nickname`, `created_at`, `last_login_at`.
`editing_projects`(`owner_id`로 묶음): `kind`(`video`·`photo`), `status`, `size_bytes`, `failed_stage`, `retry_count`, `shorts`(JSONB 배열), `created_at`, `updated_at`.
`auth_sessions`(`user_id`로 묶음): `expires_at`.

### 2.2 목록 `/admin/users`
| 칸 | 계산 |
| --- | --- |
| 닉네임 | `nickname`(없으면 "미설정") |
| 이메일 | 가림 값(2.3). 이름(`name`)은 보이지 않는다(목록에 필요 없음) |
| 제공자 | `provider` |
| 가입 | `created_at` |
| 최근 로그인 | `last_login_at` |
| 최근 활동 | `max(editing_projects.updated_at)`, 없으면 최근 로그인 |
| 프로젝트 | 전체 수, 그중 영상(`kind=video`)·사진(`kind=photo`) |
| 완료·실패 | `status=done` 수, `status=failed` 수 |
| 만든 숏폼 | `done` 프로젝트의 `jsonb_array_length(shorts)` 합 |
| 올린 용량 | `size_bytes` 합 |
| 살아 있는 세션 | `auth_sessions.expires_at > now` 수 |

- 정렬: 최근 활동 내림차순, 한 쪽 50명, 커서는 `(최근 활동, id)`.
- 상세 `/admin/users/{id}`: 위 값 + 프로젝트 목록(`id`, `kind`, `status`, `failed_stage`, `created_at`). 파일 이름(`filename`), 자막(`transcript`), 등장인물(`persons`), 홍보 요청문(`prompt`)은 **보이지 않는다**(고객 콘텐츠라 운영 지표에 필요 없음). 영상·사진 미리보기도 없다.

### 2.3 개인정보 최소 노출
- 이메일 가림: 로컬부 앞 2자 + `***` + `@도메인`(로컬부가 2자 이하면 첫 1자). 예 `ab***@gmail.com`. 가림은 서버가 해서 보낸다(원문이 브라우저로 가지 않는다).
- 원문 보기: `POST /api/v1/admin/users/{id}/email`(GET이 아니라 POST — 미리 불러오기·캐시에 안 걸리게, `Cache-Control: no-store`). 부를 때마다 감사 로그 `reveal_email`.
- 이름은 API 응답에 아예 넣지 않는다. 필요해지면 같은 방식의 원문 보기를 더한다.
- 목록 내려받기(CSV)는 만들지 않는다.
- 구현(PR 2): 원문 보기의 감사 기록도 미들웨어가 남기는 한 줄이다. 라우트가 `request.state`에 대상과 사유를 적으면 그 호출은 `view` 대신 `reveal_email`(`target=user:<id>`, `reason`)로 남는다. 없는 사용자(404)도 시도로 남고, 사유가 형식에 맞지 않아(422) 라우트에 닿지 않은 호출은 `view`로 남는다. 본문 `{reason?}`은 생략할 수 있다. 커서를 읽을 수 없으면 422.

### 2.4 보관 기간(추천, 7장 4번)
- 고객 데이터 자체의 보관 기간은 이 설계가 정하지 않는다. 지금 탈퇴(계정 삭제) 기능이 없고, PR #27 이 `[보유 기간 정책 확정 필요]`로 남겼다. 대시보드는 있는 행을 읽기만 한다.
- `admin_audit_logs`: **2년**. 관리자는 개인정보를 다루는 사람(개인정보취급자)이라 그 접속 기록 보관 의무가 있는 것으로 안다(개인정보의 안전성 확보조치 기준, 1년 이상·경우에 따라 2년). 법률 확인 전이라 긴 쪽을 추천한다. 행 수가 적어(관리자 1~2명) 부담이 없다.
- `access_logs`: 4.4.

## 3. 인사이트 화면

### 3.1 서비스 지표 `/admin/insights`
| 지표 | 데이터 | 있음/새로 |
| --- | --- | --- |
| 가입 수(일·주) | `identity_users.created_at` | 있음 |
| 활성 사용자(7일) | `last_login_at` 또는 프로젝트 `updated_at`이 7일 안 | 있음 |
| 프로젝트 수(일, 종류별) | `editing_projects.created_at`, `kind` | 있음 |
| 완료율 | `status=done` / (done + failed) | 있음 |
| 단계별 성공·실패 | `editing_jobs.kind`별 `status` 수, `attempts` > 1 비율 | 있음 |
| 실패 단계·까닭 | `editing_projects.failed_stage`, `failure_code` | 있음 |
| 대기 시간 | 작업 `claimed_at - created_at`(중앙값·p90) | 있음(`claimed_at`은 2026-12-14부터, 그 전 행은 뺀다) |
| 처리 시간 | 성공 작업 `updated_at - claimed_at`(중앙값·p90, kind별) | 있음(재시도된 작업은 마지막 시도만) |
| 업로드 용량 | `size_bytes` 합 | 있음 |
| 사용자 재시도 | `retry_count` 분포 | 있음 |
| **LLM 비용** | 작업자가 `claude -p` 봉투의 `total_cost_usd`를 받지만(`docs/design/worker-llm.md`) 서버로 보내지 않는다 | **새로** |
| 화면 방문 | 4장 | **새로** |

- 기간은 오늘·7일·30일 세 가지만. 그래프는 일 단위 막대 하나와 표.
- 구현(PR 2): 기간과 일별 묶음은 **한국 날짜** 기준이다(기간 첫날 한국 자정부터, 빈 날은 0). 기간은 행을 만든 시각(`created_at`)으로 거른다. 활성 사용자는 기간과 상관없이 최근 7일. 대기·처리 시간은 전체 하나가 아니라 **작업 종류별**로 보이고, 대기는 첫 시도에 받은 작업(`attempts = 1`)만 센다(재시도된 작업의 `claimed_at`은 마지막 시도라 앞선 처리 시간이 섞인다). 처리는 성공 작업만.
- LLM 비용을 모으는 길(7장 6번): complete `result`에 선택 키 `llm_cost_usd`(숫자, 0 이상)를 더하고 `editing_jobs`에 같은 이름의 열을 둔다. 계약 변경이라 `docs/spec/job-results.schema.json`, 백엔드 pydantic, 작업자를 함께 고친다(ARCHITECTURE 5절). 선택 키라 옛 작업자도 그대로 돈다. 내 Claude 로그인으로 도는 호출(`CUTPICK_LLM_AUTH=login`)은 과금이 없어 봉투 값이 실제 청구와 다를 수 있음을 화면에 적는다. 이 일은 별도 PR(6.6의 PR 5).
- **구현(PR 5, 2026-12-16)**:
  - 작업자: `run_claude`가 봉투의 `total_cost_usd`를 프로세스 안 합계에 더하고(실패 응답 봉투 포함), 루프가 작업을 받을 때 비우고 complete 때 `llm_cost_usd`(소수 6자리)로 보낸다. 로컬 Ollama와 LLM을 부르지 않는 작업은 0이다. 작업자는 한 번에 작업 하나만 처리해서 합계가 섞이지 않는다.
  - 계약: `job-results.schema.json`의 다섯 결과 모두에 선택 속성 `llm_cost_usd`(`$defs/llm_cost_usd`, 0~1000), 백엔드는 공통 부모 `JobResult`에 같은 필드. 자세한 규칙은 `docs/spec/editing-worker-contract.md` 4장.
  - 백엔드: `editing_jobs.llm_cost_usd`(`Numeric(10,4)`, NULL 허용) 열과 마이그레이션 `a1d2ecaf74fd`(열 추가만, 데이터 이전 없음). complete가 `Job.succeed`에 넘겨 저장한다. 키가 없으면 NULL이다.
  - 관리자 API: `GET /api/v1/admin/llm-costs?range=today|7d|30d`(기본 7d). 성공한 작업을 (한국 날짜, 작업 종류)로 묶어 `{range, since, total_usd, rows: [{day, kind, cost_usd, jobs, unreported_jobs}]}`를 준다. 날짜는 완료 시각(`updated_at`)의 Asia/Seoul 날짜이고, `unreported_jobs`는 비용을 알리지 않은(옛 작업자) 성공 작업 수다. 화면은 인사이트 화면(`/admin/insights`)의 "LLM 비용(claude)" 절: 같은 기간 버튼을 따르고, 합계·비용 모름 건수·날짜×단계 표와 청구서와 다를 수 있다는 안내를 둔다(2026-12-16).
  - 빠지는 비용: 실패한 시도(fail·리스 만료)의 호출 비용은 보내지 않아 합계에 없다. devlog의 로그인 호출은 작업자 작업이 아니라 처음부터 들어오지 않는다.
  - 배포 순서: **백엔드 먼저**. 결과 객체가 정의 밖 키를 거부해서, 옛 백엔드는 새 작업자의 complete를 422로 거절하고 작업자는 그 작업을 다시 시도하지 않는 실패로 보고한다(사용자 프로젝트가 실패). `scripts/deploy.sh`는 백엔드 컨테이너를 먼저 올린 뒤 작업자를 다시 띄우므로 같은 커밋의 자동 배포는 이 순서를 지킨다. `BACKEND_TAG`로 백엔드를 옛 이미지에 고정해 둔 동안에는 작업자를 다시 띄우지 않는다.

### 3.2 devlog·studio 성과 보고 연결
- 원천: `devlog/out/reports/weekly-<YYYY-Www>.json`(3B, `week`, `start`, `end`, `posts`, `linked`, `baseline_views`, `suggest`)과 같은 이름의 `.md`. 이 파일은 운영 PC의 `~/srv/short-form/devlog/out/`에 있고 백엔드 컨테이너는 지금 볼 수 없다.
- **추천: 읽기 전용 볼륨**. `docker-compose.prod.yml`의 backend에 `~/srv/short-form/devlog/out/reports:/data/devlog-reports:ro`를 더하고 설정 `DEVLOG_REPORTS_DIR`로 받는다. admin BC의 outbound 파일 어댑터가 `weekly-*.json` 최근 8개를 읽어 주간 표(받은 게시물, 연결 게시물, 기준선 조회, 축별 제안)를 보인다. 비어 있거나 폴더가 없으면 "보고 없음"을 보인다(로컬·테스트).
- 대안: devlog 타이머가 보고를 만든 뒤 내부 API로 서버에 올림(DB 저장). 기록이 DB에 모이지만 devlog에 토큰·HTTP 코드가 늘고 실패 경로가 생긴다. 파일이 이미 원본이라 지금은 볼륨이 단순하다(7장 5번).
- 구현(PR 2): `GET /insights/weekly-reports`는 `{connected, reports}`. 설정이 비었거나 폴더가 없으면 `connected=false`(화면 "연결 안 됨"), 폴더는 있는데 파일이 없으면 빈 목록(화면 "보고 없음"). 읽지 못하는 파일은 경고 로그만 남기고 건너뛴다. 표의 "연결 게시물"은 `linked` 배열의 길이다. 볼륨은 `docker-compose.prod.yml`에 넣었고 운영 반영(재생성)은 사람이 한다.
- 일일 `daily-*.md`와 인스타 원시 스냅숏(`devlog/out/insights/`)은 보이지 않는다. 주간 JSON만으로 "무엇을 더 만들지"가 보인다.
- studio 지표(`variant_throughput` 등)는 지금 파일로 남는 정해진 형식이 없다. 형식이 정해지면 같은 볼륨 방식으로 더한다(이번 범위 밖).

## 4. 방문 로그

### 4.1 무엇을 어디서 모으나
| 출처 | 방식 | 모으는 것 |
| --- | --- | --- |
| API(`api.cutpick.co.kr`, Cloudflare Tunnel → FastAPI) | core에 요청 기록 미들웨어 | 모든 요청 한 줄 |
| 화면(`cutpick.co.kr`, Vercel) | **추천: 자체 비콘**. 화면이 경로가 바뀔 때 `POST /api/v1/beacon` `{path, referrer_host}`. 쿠키를 새로 만들지 않는다 | 페이지 방문 |

API 요청 기록 미들웨어(`core/matrix/grid_..._access_log_manager.py`, 이름은 core 관례를 따른다):
- 응답이 나간 뒤 따로 연 DB 세션으로 한 줄을 넣는다(요청 트랜잭션과 분리, 기록 실패는 경고 로그만 남기고 응답에 영향 없음).
- 열: `id`, `at`, `method`, `path`(질의 문자열 제외, 512자 자름), `route`(FastAPI 경로 틀, 없으면 NULL — 404 판정용), `status`, `duration_ms`, `ip_hash`, `ip_prefix`, `country`(`CF-IPCountry`), `ua`(200자 자름), `user_id`(세션이 확인된 경우만), `event`(아래), `source`(`api`·`beacon`).
- `event`: 라우터가 `request.state.security_event`에 적은 값. 로그인 거절(`login_denied`, 웹 콜백은 302라 상태 코드로는 안 보인다), OAuth 실패(`oauth_failed`·`oauth_expired`), 토큰 로그인 실패(`token_invalid`). 미들웨어는 이 값만 읽으므로 identity가 core 기록 코드를 import하지 않는다. 로그인 거절이면 `email_hash`(HMAC)와 가린 이메일을 `detail`에 함께 넣는다(같은 사람의 반복을 세려고).
- 빼는 것: `/health`(30초마다 healthcheck), `/api/v1/internal/*` 중 **작업자 토큰이 맞는** 요청(작업자 폴링이 표를 채운다). 토큰이 틀린 internal 요청(401)은 남긴다(감지 R4).
- 실제 IP: 요청은 모두 cloudflared 컨테이너에서 오므로 `request.client`는 쓸모가 없다. `CF-Connecting-IP`를 쓴다. 백엔드 포트는 `127.0.0.1:8000`에만 열려 있어 외부가 이 헤더를 꾸며 직접 들어올 길이 없다. 헤더가 없으면(로컬) `request.client.host`.

### 4.2 화면 방문: Vercel Analytics와 자체 수집 비교
| | Vercel Web Analytics | 자체 비콘(추천) |
| --- | --- | --- |
| 비용 | 요금제별 무료 한도와 초과 과금(**확인 필요**, 이 문서는 가격을 확인하지 않았다) | 서버 한 줄 저장. 0원 |
| 개인정보 | 쿠키 없이 집계한다고 안내하지만 외부 회사로 방문 정보가 가므로 처리방침에 위탁·국외 이전 항목이 는다 | 우리 DB에만. 4.3 규칙 그대로 |
| 한 곳에서 보기 | Vercel 대시보드 따로 | 관리자 화면에서 API 로그와 함께 |
| 봇 | Vercel이 거른다 | JS를 돌리는 방문만 남아 단순 스캐너는 자연히 빠진다. 대신 화면 도메인 스캔은 보이지 않는다(4.5) |
| 작업 | 패키지 하나 | 비콘 라우트 하나 + 화면 훅 하나 |

- 비콘은 로그인 없이 받는다(`/`·`/login` 방문도 세야 한다). 남용을 막으려고 본문 1KB 상한, `path`는 `/`로 시작하는 256자 이하만, 같은 `ip_hash`에서 분당 60회 넘으면 버린다(감지 R2가 따로 센다).

### 4.3 IP 저장 방식
- **추천: HMAC 해시 + 잘라 저장.** `ip_hash` = HMAC-SHA256(`ACCESS_LOG_IP_KEY`, 원문 IP) 앞 32자. `ip_prefix` = IPv4는 /24(`203.0.113.0/24`), IPv6는 /48. 원문 IP는 저장하지 않는다.
- 2026-12-21부터 용도별 하위 키를 쓴다: 하위 키 = HMAC-SHA256(`ACCESS_LOG_IP_KEY`, 라벨), `ip_hash`는 `cutpick/ip-hash/v2`, 로그인 거절 `email_hash`는 `cutpick/email-hash/v2` 라벨. 같은 값이라도 IP 해시와 이메일 해시가 달라 서로 맞춰 볼 수 없다. 새 환경 변수는 없고, 그 전 해시와는 이어지지 않는다(감지 창이 짧아 감수, 형식이 같아 버전 접두어는 두지 않는다).
- 해시는 같은 IP의 반복을 세는 데(감지 R1~R4), 앞자리는 Cloudflare 규칙으로 대역을 막을 때 쓴다. 정확한 IP가 필요하면 Cloudflare 대시보드의 보안 이벤트에서 본다.
- 키 없는 SHA-256은 IPv4 전체(약 43억 개)를 다 해시해 되돌릴 수 있어 쓰지 않는다. 키는 운영 `backend/.env`에만 둔다. 키를 바꾸면 이전 해시와 이어지지 않는다(감지 창이 길어야 하루라 문제없음).
- User-Agent는 200자로 자르고 그대로 둔다(규칙 R6에 필요, 단독으로 사람을 가리키기 어렵다).

### 4.4 보관 기간(추천, 7장 4번)
- `access_logs`: **90일** 뒤 지운다. 감지 창은 길어야 24시간이고, 방문 추세는 90일이면 충분하다.
- 지우는 방법: `backend/scripts/`에 정리 명령(90일 넘은 `access_logs` 행 삭제)을 두고, 이미 매일 도는 DB 백업 단위가 백업 뒤에 부른다. 새 타이머를 만들지 않는다. 요청 처리 중에 지우는 방식은 응답을 느리게 할 수 있어 쓰지 않는다.
- 일별 집계(방문 수, 경로별 수)는 따로 저장하지 않는다. 90일 안은 원본에서 바로 센다. 더 긴 추세가 필요해지면 그때 집계 테이블을 만든다.

### 4.5 범위와 한계
- 화면 도메인(`cutpick.co.kr`)에 온 스캐너(`/wp-admin` 등)는 Vercel이 받아 404를 내므로 우리 로그에 없다. 감지는 API 도메인만 본다. 화면 쪽 이상은 Vercel 로그·Cloudflare(도메인이 Cloudflare 프록시 뒤인지 **확인 필요**)에서 사람이 본다.

### 4.6 개인정보처리방침(PR #63)에 더할 항목
처리방침(PR #63)에 아래를 넣는다.
- 처리 항목: 서비스 이용 기록(접속 시각, 요청 경로, 응답 결과, 브라우저 정보(User-Agent), 국가, 접속 IP의 일부(앞 3자리 묶음)와 되돌릴 수 없게 바꾼 값). 로그인 거절 시 입력된 이메일의 가린 값과 바꾼 값.
- 목적: 부정 이용 방지, 보안 사고 확인, 서비스 개선(방문 통계).
- 보유 기간: 이용 기록 90일, 관리자 접속 기록 2년(2.4·4.4).
- 화면 방문 기록을 자체 수집하며 쿠키나 외부 분석 도구를 쓰지 않는다는 문장(Vercel Analytics를 고르면 위탁·국외 이전 항목으로 바꾼다).
- `[서버 로그 보관 여부와 기간 확인 필요]` 자리표시를 위 값으로 채운다.

## 5. 부적절한 접근 감지

원칙: 숫자 규칙만(LLM 없음). **감지하고 보여 주기만 한다.** 막지 않는다. 막아야 하면 사람이 Cloudflare 대시보드(WAF 사용자 규칙·IP 접근 규칙)에 `ip_prefix`나 경로·UA 조건으로 넣는다. 화면에는 규칙마다 "Cloudflare에서 막는 법" 한 줄 안내만 둔다.

계산: 관리자가 `/admin/security`를 열 때 `access_logs`·`admin_audit_logs`를 SQL로 센다(별도 알림 테이블 없음). 같은 규칙·같은 `ip_hash`의 겹치는 창은 하나로 묶어 "처음·마지막 시각, 횟수"로 보인다.

| 규칙 | 조건(초안) | 등급 | 근거 |
| --- | --- | --- | --- |
| R1 허용 목록 밖 로그인 반복 | 같은 `ip_hash`의 `event=login_denied` 10분에 5회 이상, 또는 같은 `ip_hash`에서 다른 `email_hash` 1시간에 3개 이상 | 경고 | 초대받지 못한 사람은 안내를 보고 1~2번 다시 해 본다. 5번 넘게 또는 여러 계정을 바꿔 가며 하는 것은 의도된 시도다 |
| R2 요청 급증 | 같은 `ip_hash` 5분에 300건 이상(internal 제외) | 경고 | 화면 폴링이 5초 간격(`frontend/components/ProjectView.tsx` `POLL_MS`)이라 탭 하나가 5분에 약 60건. 탭 5개를 넘는 양이다 |
| R3 경로 스캔 | (가) 같은 `ip_hash`의 404(`route` 없음) 10분에 20건 이상, 또는 (나) 탐색 경로 패턴에 한 번이라도 걸림 | (가) 경고, (나) 정보(서로 다른 패턴 5개 이상이면 경고) | 정상 화면은 없는 API 경로를 부르지 않는다. 탐색 패턴: `/wp-`, `wp-login`, `xmlrpc.php`, `.env`, `.git`, `phpmyadmin`, `/cgi-bin`, `.php` 끝, `/actuator`, `/server-status`, `/.aws`, `/vendor/`. 한 번은 인터넷 상시 스캔이라 흔해 정보로 둔다 |
| R4 인증 실패 반복 | (가) 같은 `ip_hash`의 401(`/api/v1/auth/me` 제외 — 로그인 여부 확인용이라 401이 정상) 10분에 10건 이상, `oauth_failed`·`token_invalid` 포함. (나) internal 경로 401(작업자 토큰 틀림) 10분에 3건 이상 | (가) 경고, (나) 높음 | 세션 만료는 한 번 401 뒤 로그인 화면으로 간다. 작업자는 기계라 토큰이 틀릴 일이 설정 실수뿐이고, 아니라면 공격이다 |
| R5 관리자 API 접근 시도 | `/api/v1/admin/*`에 401 또는 403(`admin_only`) 한 번이라도 | 높음 | 관리자는 1~2명이고 링크는 관리자 닉네임 메뉴에만 있다. 관리자 아닌 계정의 접근은 한 번이라도 볼 가치가 있다 |
| R6 비정상 User-Agent | UA가 비었거나 도구 이름(`sqlmap`, `nikto`, `nmap`, `masscan`, `zgrab`, `nuclei`, `curl`, `python-requests`, `Go-http-client`, `wget`)을 포함, 같은 `ip_hash` 1시간에 10건 이상(internal 제외) | 정보(`sqlmap`·`nikto`·`nuclei`는 한 번에 경고) | 앱(Flutter)·브라우저는 정상 UA를 보낸다. `curl` 등은 개발자 확인일 수 있어 수가 적으면 흘린다. 공격 도구 이름은 한 번이면 충분하다 |

- 문턱값은 코드 한곳(`admin/domain`의 규칙 정의)에 두고 화면에 그대로 보인다. 처음 2주 실제 값을 보고 다시 정한다(7장 7번).
- 대시보드 표시: 상단에 지난 24시간 등급별 수, 아래 목록(규칙, 등급, `ip_prefix`, 국가, 처음·마지막, 횟수, 예시 경로 3개, UA 1개). 행을 누르면 그 `ip_hash`의 최근 요청 100건.
- **선택: 슬랙 알림**. 높음 등급만, 같은 규칙·`ip_hash`는 6시간에 한 번. 주소는 기존 `CUTPICK_ALERT_URL`과 다른 `ADMIN_ALERT_WEBHOOK`(비우면 끔). 대시보드를 열지 않아도 알려면 주기 실행이 필요해, 기존 autodeploy처럼 systemd 타이머(15분)가 `backend/scripts/` 명령을 부르는 방식이다. 첫 단계에는 넣지 않는다(6.6의 PR 6, 7장 8번).

## 6. 구조

### 6.1 새 BC `backend/apps/admin`
`_template`을 복사해 만든다(`backend/apps/CLAUDE.md`). 읽기 전용 BC다.
- `domain`: 이메일 가림(값 객체), 감지 규칙 정의와 판정(순수 함수, 합성 로그로 시험), 오류 `AdminOnly`는 core에 둔다(1.2, `AccessRestricted`와 같은 자리).
- `app/ports/output`: `CustomerReader`, `ServiceMetricsReader`, `AccessLogReader`, `AuditLog`(쓰기), `WeeklyReportReader`. `ports/input`: 화면 하나에 유스케이스 하나.
- `adapter/outbound`: `orms`(`admin_audit_logs`만), SQL 읽기 어댑터, 주간 보고 파일 어댑터.

**다른 BC의 테이블을 어떻게 읽나**(7장 3번). ARCHITECTURE 4절은 "다른 BC의 데이터는 자기 `ports/output`으로 선언하고 HTTP나 이벤트 어댑터로 구현"하라고 한다.
- 추천: `ports/output`은 그대로 선언하고, 구현은 **테이블 이름으로 읽는 SQL 어댑터**(`sqlalchemy.table("identity_users", column(...))`, 다른 BC의 ORM·코드는 import하지 않음). core `current_user_id`가 이미 같은 방식으로 `identity_users.email`을 읽는다. 쓰기는 하지 않는다. 테이블 열이 바뀌면 깨지므로 6.5의 통합 테스트가 실제 마이그레이션 뒤 스키마로 돈다.
- 대안: identity·editing에 내부 집계 API를 만들고 HTTP로 부름. 경계는 깨끗하지만 같은 프로세스 안에서 HTTP를 부르고 BC마다 집계 코드가 는다. 고객 목록 한 쪽에 세 번의 왕복이다.
- 이 예외는 "읽기 전용 관리 BC만"으로 ARCHITECTURE 4절에 한 줄로 적는다(승인되면).

`access_logs` ORM과 기록 미들웨어는 core에 둔다(모든 요청을 보는 인프라, `auth_sessions`와 같은 이유). 그래서 `alembic/env.py`에 직접 import를 더한다.

### 6.2 DB 테이블·마이그레이션
| 테이블 | 위치 | 주요 열 | 인덱스 |
| --- | --- | --- | --- |
| `access_logs` | core | 4.1 목록 | `(at)`, `(ip_hash, at)`, `(status, at)` |
| `admin_audit_logs` | admin BC | 1.4 목록 | `(at)`, `(actor_user_id, at)` |
| `editing_jobs.llm_cost_usd`(열) | editing | `Numeric(10,4)` NULL | 없음 |

- 마이그레이션은 PR마다 하나(`db-migration` 스킬 절차, upgrade·downgrade 확인). 기존 행을 바꾸지 않으므로 데이터 이전이 없다.
- 양: API 요청이 하루 수천 건 수준(폴링 포함, 지금 사용자 수 기준 추정)이면 90일에 수십만 행. 인덱스 세 개로 충분하다.

### 6.3 API(`/api/v1/admin`, 모두 `CurrentAdminIdDep`)
| 요청 | 응답 |
| --- | --- |
| `GET /me` | `{id, nickname}` — 화면이 관리자인지 확인 |
| `GET /users?cursor=` | 2.2 목록(이메일 가림) |
| `GET /users/{id}` | 상세(2.2) |
| `POST /users/{id}/email` | `{email}` 원문, `no-store`, 감사 로그 |
| `GET /insights?range=today\|7d\|30d` | 3.1 지표 |
| `GET /insights/weekly-reports` | 3.2 최근 8주 |
| `GET /llm-costs?range=today\|7d\|30d` | LLM 비용 일별·작업 종류별 합계(3.1, PR 5) |
| `GET /feedback?range=today\|7d\|30d` | 숏폼 평가(D4, 2026-12-17): `{range, since, total, good, bad, good_ratio(평가가 없으면 null), reasons: [{reason, count}](많은 것부터), recent: [{project_id, short_id, rating, reasons, note, training_consent, updated_at}](최근 50개), consent_only}`. 기간은 `updated_at`(마지막으로 남기거나 고친 시각)으로 자른다. `editing_short_feedback`을 테이블 이름으로 읽고 `editing_projects.training_consent`와 잇는다(`SqlFeedbackReader`). `consent_only=true`면 AI 개선에 동의한 프로젝트의 평가만 센다(평가 세트에는 이것만 쓴다, 결정 2026-12-17). 메모는 90일 뒤 지워진다(`docs/design/backend-editing.md`) |
| `GET /visits?range=` | 일별 방문 수, 상위 경로 20, 상위 참조 도메인 10, 국가별 수 |
| `GET /security?hours=24` | 5장 감지 목록과 등급별 수 |
| `GET /security/ip/{ip_hash}` | 그 해시의 최근 요청 100건 |
| `GET /audit?cursor=` | 감사 로그 |

로그인 필요 없는 새 API는 `POST /api/v1/beacon` 하나(4.2).

### 6.4 화면 경로
`/admin`(요약: 오늘 가입·프로젝트·실패, 감지 높음 수. PR 2에서는 각 화면으로 가는 목록만 두고 숫자는 감지 화면과 함께 더한다) · `/admin/users` · `/admin/users/[id]` · `/admin/insights` · `/admin/visits` · `/admin/security` · `/admin/audit`. 관리자가 아니면 404 화면. 디자인은 기존 화면 토큰을 쓰고 표 위주로 단순하게.

### 6.5 통과 조건(기계 검사)
| 이름 | 검사 | 위치 |
| --- | --- | --- |
| `admin_forbidden_all` | 앱에 등록된 `/api/v1/admin` 경로를 **모두** 모아(하드코딩 목록 아님) 관리자 아닌 로그인 계정 → 403 `admin_only`, 로그인 안 함 → 401, 관리자 → 판정 통과(401·403·5xx 아님. 경로 변수를 임의 값으로 채우므로 404는 나올 수 있다). 경로 수가 0이면 실패 | `backend/tests/integration/admin/` |
| `admin_empty_closed` | `ADMIN_EMAILS` 빈 값에서 누구도 관리자가 아님 | 같은 곳 |
| `admin_denied_audited` | 403마다 `admin_audit_logs`에 `denied` 한 줄 | 같은 곳 |
| `email_masked` | `/users` 응답 어디에도 원문 이메일·`name`이 없음(응답 JSON 문자열 검색), 원문 보기는 감사 로그 한 줄 | 같은 곳 |
| `rules_synthetic` | R1~R6마다 합성 로그로 "문턱 바로 아래 → 안 걸림, 문턱 → 걸림, 창 밖 → 안 걸림" 세 경우 | `backend/tests/pure/admin/` |
| `access_log_fields` | 요청 한 번에 한 줄, 원문 IP가 어느 열에도 없음, `/health`·정상 작업자 요청은 안 남음, 틀린 작업자 토큰은 남음, 기록 실패해도 응답은 그대로 | `backend/tests/integration/` |
| `cf_ip` | `CF-Connecting-IP`가 있으면 그것으로, IPv4 /24·IPv6 /48 자르기 | `backend/tests/pure/core/` |
| `layers` | 기존 의존 방향 검사 통과(admin이 다른 BC를 import하지 않음) | `backend/tests/architecture` |
| 전체 | `scripts/check.sh` | CI |

### 6.6 작업 순서(PR 나누기)
1. **관리자 판정**: `ADMIN_EMAILS`, `current_admin_id`, `AdminOnly` 403, admin BC 뼈대, `admin_audit_logs`, `GET /admin/me`, 화면 `/admin` 빈 틀. 검사 `admin_forbidden_all`·`admin_empty_closed`·`admin_denied_audited`.
2. **고객 정보**: `/users`·상세·이메일 원문 보기, 화면. 검사 `email_masked`. 인사이트 `/insights`·`/insights/weekly-reports`와 주간 보고 볼륨도 여기서 했다(이미 있는 데이터만 써서 수집을 기다릴 필요가 없다).
3. **방문 로그 수집**: core 미들웨어, `access_logs`, `CF-Connecting-IP`, 로그인 이벤트 표시, 비콘, 90일 정리, 처리방침 항목 메모. 검사 `access_log_fields`·`cf_ip`. 이 PR부터 데이터가 쌓이므로 처리방침(PR #63)과 순서를 맞춘다.
   - 구현(PR 3, 2026-12-16): `core/matrix/grid_operator_access_log_manager.py`(미들웨어·`access_logs` ORM·`POST /api/v1/beacon`), 마이그레이션 `593a14c6e0a3`, 설정 `ACCESS_LOG_IP_KEY`(비면 `ip_hash` NULL과 시작 경고), 정리 `backend/scripts/prune_access_logs.py`(백업 스크립트 끝에서, 뒤에 `prune_expired_records.py`로 이름을 바꾸고 만료 세션·2년 넘은 관리자 열람 기록도 함께 지운다). 4.1 열에 `detail`(JSONB, 로그인 거절의 `email_hash`·`email_masked`)과 `referrer_host`(비콘, 6.3 `/visits`용)를 더했다. CORS 사전 확인(OPTIONS)은 남기지 않는다. 비콘 분당 상한은 키가 없으면 `ip_prefix`로 센다. 감사 로그 `ip_hash`도 같은 값으로 채운다.
4. **방문·감지 화면**: `/visits`, `/security`(인사이트와 주간 보고 볼륨은 PR 2로 옮겼다). 검사 `rules_synthetic`.
   - 구현(PR 4 백엔드, 2026-12-16): `GET /visits?range=`, `GET /security?hours=`(1~168, 기본 24), `GET /security/ip/{ip_hash}`(32자 16진). 규칙과 문턱값은 `admin/domain/value_objects/security_rules.py` 한곳, `access_logs`의 필요한 열만 창 안에서 읽어(`SqlAccessLogReader`) 열 때마다 판정한다. 키가 없는 줄은 `ip_prefix`로 묶는다. 같은 규칙의 (가)·(나) 조건은 따로 묶여 한 IP에 R3·R4가 두 줄일 수 있다. R4(가)는 internal 경로를 빼고((나)가 따로 센다), R6은 internal을 뺀다. R3(나)는 한 경로가 여러 패턴에 걸리면 모두 센다. 화면(`/admin/visits`, `/admin/security`, `/admin/security/ip/[hash]`)도 같은 PR. R3(나)는 비콘 줄(접속자가 보낸 화면 경로)을 세지 않는다. 감지는 한 번에 최대 20만 줄(`MAX_SECURITY_EVENTS`)만 읽고, 넘으면 최근 쪽만 판정해 응답 `truncated: true`로 알린다.
5. **LLM 비용**(선택): 계약에 `llm_cost_usd`, 작업자·백엔드·스키마 함께. 관리자 API `GET /llm-costs`(3.1 구현 메모). 화면 표시는 인사이트 화면(`/admin/insights`)에 붙였다(2026-12-16).
6. **슬랙 알림**(선택): 높음 등급, 타이머.
   - 구현(PR 6, 2026-12-16): `backend/scripts/send_admin_alerts.py`(유스케이스 `SendSecurityAlertsService`)를 `backend/deploy/cutpick-admin-alerts.timer`가 15분마다 운영 백엔드 컨테이너 안에서 부른다. 24시간 줄을 `detect`로 판정해 마지막 줄이 30분 안인 높음 감지만, 같은 규칙·키(`ip_hash`, 없으면 `ip_prefix`)는 6시간에 한 번, 한 실행의 여러 건은 한 메시지로 보낸다. 보낸 기록은 `admin_alerts_sent`(마이그레이션 `7657ff58e1cb`, 7일 뒤 같은 명령이 지움)에 성공한 것만 남기고, 보내기 실패는 종료 코드 1(`OnFailure` 실패 알림). 메시지는 규칙·등급·IP 대역·국가·횟수·처음/마지막(한국 시간)·예시 경로·관리자 화면 주소만 담고 `ip_hash`·원문 IP·이메일은 넣지 않는다. 설정 `ADMIN_ALERT_WEBHOOK`(비면 끔).

PR 1·2는 3 없이도 쓸모가 있다. 3은 수집이 먼저 돌아야 4의 화면에 볼 것이 생긴다.

## 7. 사람이 정할 것
| # | 질문 | 추천 | 근거 |
| --- | --- | --- | --- |
| 1 | 관리자를 무엇으로 정하나 | **별도 `ADMIN_EMAILS`**, 처음 값은 지금 `ALLOWED_EMAILS`와 같게, 비면 아무도 아님 | 개발 제한을 풀어도 관리자가 그대로다. 코드 변경이 가장 작다(1.1) |
| 2 | 관리자 아닌 계정에 403인가 404인가 | **403 `admin_only`** | 경로는 화면 번들에 이미 보인다. 감지 R5가 세기 쉽다 |
| 3 | admin BC가 다른 BC 테이블을 읽는 방법 | **테이블 이름으로 읽는 SQL 어댑터(읽기 전용)**, ARCHITECTURE에 예외 한 줄 | core가 이미 같은 방식이다. 내부 HTTP는 같은 프로세스에서 왕복만 늘린다(6.1) |
| 4 | 보관 기간 | 방문 로그 **90일**, 관리자 감사 로그 **2년** | 감지 창은 하루, 추세는 90일로 충분. 관리자 접속 기록은 법정 보관 의무가 있는 것으로 알아 긴 쪽(법률 확인 필요) |
| 5 | 주간 보고를 서버가 읽는 방법 | **읽기 전용 볼륨** | 파일이 이미 원본이고 devlog 코드를 건드리지 않는다(3.2) |
| 6 | LLM 비용을 모을까 | **모은다, 선택 키 `llm_cost_usd`로 별도 PR** | 지금은 어디에도 남지 않는다. 선택 키라 옛 작업자와 호환된다 |
| 7 | 감지 문턱값 | 5장 초안으로 시작, **2주 뒤 실제 값으로 다시 정함** | 지금 트래픽 분포 자료가 없다 |
| 8 | 슬랙 알림 | **높음 등급만, 나중 PR**, 웹후크 따로 | 처음에는 대시보드로 충분. 실패 알림과 섞이지 않게 |
| 9 | 화면 방문 수집 | **자체 비콘** | 외부 위탁 항목이 늘지 않고 비용 0원. Vercel 가격·보관 기간은 이 문서에서 확인하지 않았다 |
| 10 | IP 저장 | **HMAC 해시 + /24·/48 앞자리**, 원문 저장 안 함 | 반복 세기와 대역 차단에 충분. 정확한 IP는 Cloudflare에서 본다 |
| 11 | 처리방침(#27) 순서 | **PR 3(수집) 머지 전에 처리방침에 항목을 넣는다** | 모으기 전에 알려야 한다. #27 은 지금 닫혀 있다 |

## 8. 하지 않는 것
- 자동 차단(IP 막기, 계정 잠금, 요청 제한). 막는 일은 사람이 Cloudflare에서 한다.
- 고객 정보 수정·삭제, 프로젝트 대신 조작, 다른 사용자로 로그인.
- 고객 콘텐츠(파일 이름, 자막, 영상, 사진, 홍보 요청문) 보기.
- 역할 여러 단계(읽기 전용 관리자 등), CSV 내려받기, LLM 요약.
