# 백엔드 코드 리뷰: editing BC 1차 구현과 2차 보완

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-03 · 대상: 1차는 커밋 `56268cc`, 2차는 그 뒤의 작업 트리(`backend/`, `.github/`, `.claude/`, `harness/tools/`) · 기준 문서: `docs/plans/planA.md`, `docs/design/backend-editing.md`
> 1~7장은 1차 리뷰 기록이고, 2차(후속 과제 반영, QA 2차, 코드 리뷰, CI/CD, 개발 도구)는 8장부터다.
> 이 문서에는 실제로 실행한 검증과 그 결과만 적었다. 실행하지 않은 것은 "미검증"으로 표시했다.

## 1. 결론

**조건부 병합 가능.** 재현된 결함 중 500 오류, 데이터 유실, 크기 우회 7건은 이 리뷰 안에서 고쳤고 회귀 테스트도 붙였다. 남은 항목은 설계 공백이거나 운영 개선이라 다음 마일스톤 과제로 넘긴다(6장). 다만 6장의 **F-1(R2 버킷 CORS)** 과 **F-2(EDL·산출물 이름 계약)** 는 프론트엔드·작업자 연동을 시작하기 전에 끝내야 한다.

## 2. 구현 범위

AI 모델 선정과 작업자(`worker/`) 구현은 제외했다. 기획서 5장의 "API 서버 + Postgres 작업 큐 + R2 presigned" 부분만 구현했다.

| 구분 | 내용 |
| --- | --- |
| BC | `backend/apps/editing` 하나. Aggregate는 `Project`, `Job` 두 개 |
| 코드량 | 앱 코드 약 2,380줄, 테스트 약 1,790줄 |
| 공개 API (`/api/v1/projects`) | 생성(업로드 URL 발급), 업로드 완료, 조회, 주인공 선택, 자막 조회·확정, 숏폼 목록(다운로드 URL) |
| 작업자 API (`/api/v1/internal/jobs`, `X-Worker-Token`) | claim, heartbeat, complete, fail, artifact-urls |
| 큐 | `editing_jobs` 테이블, `SELECT … FOR UPDATE SKIP LOCKED`, 리스 만료 후 재획득, 시도 횟수 소진 시 정리 |
| 저장소 | Cloudflare R2(boto3, S3 호환). 업로드 PUT 서명에 Content-Type과 Content-Length를 함께 묶음 |
| 마이그레이션 | `backend/alembic/versions/2026_12_03_1331-e6dc18712008_editing_tables.py` |
| 기존 파일 변경 | `main.py`(라우터·오류 핸들러 등록), `core/matrix/grid_keymaker_secret_manager.py`(설정 9개), `.env.example`, `requirements.txt`(`boto3==1.44.18`) |

### 기획서와 달라진 점 (팀 확인 필요)

1. **BC를 하나로 합쳤다.** 기획서 5.2는 `media`·`editing` 두 BC였다. 업로드 완료가 곧 첫 작업 생성이라, 둘로 나누면 같은 프로세스 안에서 BC끼리 HTTP 어댑터로 호출해야 한다. 두 번째 사용처가 생기면 그때 나눈다.
2. **작업자 결과 경로를 둘로 나눴다.** 기획서의 `POST /internal/jobs/{id}/result` 하나 대신 `/complete`와 `/fail`을 쓴다. 기획서 5장 문구도 이에 맞춰 고쳐야 한다.
3. **`awaiting_upload` 상태를 추가했다.** 기획서 상태 목록은 `uploaded`부터 시작한다.

## 3. 진행 과정

1. 뼈대: `_template`을 복사하고 설계 문서의 파일 72개를 먼저 만들었다.
2. 설계: 이름, 시그니처, 상태 머신을 `docs/design/backend-editing.md`에 고정했다.
3. 구현(서브에이전트, 테스트 먼저):
   - 1단계: 도메인과 유스케이스
   - 2단계: outbound(ORM, 저장소, R2, 마이그레이션)와 inbound(API, 의존성 조립)를 병렬로
4. QA: 페르소나 4명이 각자 전용 DB에서 직접 재현해 보며 검증했다.
5. 수정: 재현된 결함 7건을 고쳤다. 각 건마다 실패하는 테스트를 먼저 썼다.
6. 재검증: 전체 검사를 다시 실행하고, 결함 일부를 따로 다시 재현했다.

## 4. 실행한 검증

| 명령 / 절차 | 결과 |
| --- | --- |
| `./scripts/check.sh` (문서 그래프, 백엔드 테스트, 프론트 타입) | exit 0. 문서 13개 통과, 백엔드 193 passed, 타입 검사 통과 |
| `pytest tests/pure` | 154 passed |
| `pytest tests/integration` (Postgres 16, `app_test`) | 33 passed |
| `pytest tests/architecture` (의존 방향) | 6 passed |
| alembic upgrade → downgrade base → upgrade, `alembic check` | 성공, 모델과 마이그레이션 차이 없음 (outbound 구현 에이전트 보고) |
| SKIP LOCKED 동시성: 두 연결 테스트 + QA의 8스레드 × 작업 20개 | 중복 claim 0건, 교착 0건 |
| 잠금 회귀 확인: use case의 `for_update=True`를 모두 False로 바꿔 실행 | 잠금 테스트 2건 실패를 확인한 뒤 원복 |
| 리뷰어 재확인: NUL 파일명, CRLF가 들어간 content_type | 둘 다 422 |

**실행 환경**
- PostgreSQL은 Docker 컨테이너 `shortform-postgres`(postgres:16, `localhost:5432`, DB `app`·`app_test`)로 띄웠다.
- QA용 DB로 `qa_fe_test`, `qa_worker_test`, `qa_sec_test`, `qa_arch_test`를 따로 만들었다.
- `frontend`는 `npm install` 후 타입 검사를 했다.

**미검증**
- 실제 Cloudflare R2와 Tunnel 연결, 브라우저에서 presigned PUT 업로드. 테스트는 가짜 저장소와 botocore Stubber로만 했다.
- 부하 테스트.

## 5. QA 결과

| 페르소나 | 관점 |
| --- | --- |
| 프론트엔드 개발자(P2) | 화면 4개를 이 API만으로 만들 수 있는지, 응답 형식, CORS, 멱등성 |
| AI 작업자 개발자(P4/P5) | claim payload가 충분한지, 리스와 재시도, 동시성, 결과 형식 |
| 보안 검토자 | 토큰, presigned 범위, 경로 탈출, 입력 검증, 정보 노출 |
| 백엔드 아키텍트(P1) | 트랜잭션, 잠금, 상태 머신, 계층 규칙, 테스트 품질 |

### 5.1 이번에 고친 결함 (모두 재현됨 → 테스트 추가 → 수정)

| # | 심각도 | 결함 | 수정 |
| --- | --- | --- | --- |
| 1 | major | 파일명이나 자막 수정문에 NUL 문자가 들어가면 500. 인증 없이 누구나 일으킬 수 있었다 | 공용 문자열 타입 `Text`(`app/dtos/text.py`)로 공개 입력과 작업자 입력을 모두 422로 거부 |
| 2 | major | 작업자가 보낸 300자 `person_id`가 저장된 뒤 주인공 선택에서 500(VARCHAR 255 초과) | 결과 스키마에 길이 상한(id 100자, title 200자, text 2000자), 주인공 요청도 100자 |
| 3 | major | 결과에 `Infinity`/`NaN`이 들어가면 JSONB 저장에서 500 | `allow_inf_nan=False`, edl은 `json.dumps(allow_nan=False)`로 검사, 값 객체에 `math.isfinite` 검사 |
| 4 | major | 결과 키 오타(`segments`)를 빈 자막으로 받아 조용히 성공 처리 | 모든 결과 모델에 `extra="forbid"` → 422 |
| 5 | major | presigned PUT에 크기가 서명되지 않아 신고한 크기보다 큰 파일을 올릴 수 있었다 | `ContentLength`를 서명에 포함(서명 헤더 `content-length;content-type;host` 확인) |
| 6 | minor | content_type을 `video/` 접두사로만 검사해서 CRLF 주입이나 `video/../text/html`이 통과 | `video/[a-z0-9][a-z0-9.+-]{0,100}` 전체 일치로 검사 |
| 7 | major(테스트) | 가짜 저장소가 `for_update`를 무시해서, 잠금을 빼도 테스트 156개가 모두 통과 | 가짜 저장소가 잠금을 기록하고, 데이터를 바꾸는 유스케이스 6개의 잠금을 단언 |

### 5.2 문제없음으로 확인된 것

- **트랜잭션**: 요청 하나가 트랜잭션 하나다. 저장소는 flush만 하고, 의존성 조립은 `SessionDep`만 쓴다. 도메인 오류가 나면 롤백되어 행이 0개로 남는 것을 확인했다.
- **잠금**: 순서가 항상 Job → Project라 교착 위험이 없다. 상태 전이 검사가 있어서 같은 요청을 두 번 보내도 작업이 중복 생성되지 않는다.
- **작업자 토큰**: `hmac.compare_digest`로 비교한다. 설정이 비어 있으면 항상 401이고, 토큰 검사가 본문 검증보다 먼저 일어난다.
- **산출물 이름**: `..`, 절대 경로, 역슬래시, 개행, 전각 문자, 퍼센트 인코딩, 201자 이상은 모두 거부된다. 키 접두사는 `projects/{id}/artifacts/`로 고정된다.
- **오류 응답**: 처리되지 않은 예외에도 스택이나 SQL이 노출되지 않는다.
- **상태 머신과 계층 규칙**: 상태 머신이 설계 문서 3장과 일치하고 의존 방향 규칙도 지킨다.

## 6. 남은 과제 (다음 마일스톤)

우선순위: **P0** 연동 전에 필수 / **P1** MVP 안에 / **P2** 여유 있을 때

| ID | 우선 | 출처 | 내용 | 제안 |
| --- | --- | --- | --- | --- |
| F-1 | P0 | 프론트 | R2 버킷 CORS 설정 절차가 어디에도 없다. 없으면 브라우저 업로드가 실패한다 | 허용 출처, PUT·GET, `Content-Type` 헤더, `ETag` 노출을 설정 스크립트나 문서로 남긴다 |
| F-2 | P0 | 작업자·아키텍트 | `docs/spec/`이 비어 있다. EDL 형식, 분석 산출물 이름 규칙, 작업별 payload가 계약으로 고정되지 않았다 | 기획서 5.1대로 JSON Schema로 동결하고 `frontend/contracts/`도 맞춘다 |
| F-3 | P1 | 작업자 | `source_url`은 claim할 때만 발급된다(1시간). 리스를 연장해도 원본 URL은 다시 받을 수 없다 | heartbeat 응답에 새 source_url을 넣거나 재발급 경로를 둔다 |
| F-4 | P1 | 프론트 | 처리되지 않은 500 응답에는 CORS 헤더가 없어 브라우저에서 원인 모를 CORS 오류로 보인다. R2 head 실패 등이 해당 | 저장소 오류를 도메인 오류(503)로 바꾸고, 바깥쪽에 오류를 JSON으로 바꾸는 미들웨어를 둔다 |
| F-5 | P1 | 프론트 | 업로드 URL 재발급, 실패 후 재시도, 프로젝트 목록 API가 없다. 새로고침하면 `awaiting_upload`에 영구히 남는다 | 재발급 엔드포인트와 R2·DB 고아 정리(수명주기 규칙) |
| F-6 | P1 | 작업자 | 리스가 만료됐지만 아직 아무도 가져가지 않았는데도 원래 작업자의 complete를 거부한다. 같은 작업자의 재전송도 구분하지 못한다 | running이고 같은 작업자면 허용, 이미 succeeded인 작업의 재전송은 204로 멱등 처리 |
| F-7 | P1 | 작업자 | 정리가 claim을 호출할 때만 일어난다. 작업자가 모두 꺼져 있으면 프로젝트가 진행 중으로 남는다 | 조회할 때 정리하거나 주기 작업을 둔다 |
| F-8 | P1 | 작업자 | complete할 때 산출물(썸네일, 결과 영상)이 실제로 있는지 확인하지 않는다 | `storage.head`로 확인한다 |
| F-9 | P1 | 보안 | 요청 본문, edits 개수, edl 크기에 상한이 없다(40MB 본문이 끝까지 파싱됨). 속도 제한도 없다 | 본문 크기 미들웨어, edits·edl 상한, Cloudflare 속도 제한 |
| F-10 | P1 | 프론트 | 오류 본문 형식이 세 가지로 섞여 있다(도메인 오류, 요청 검증 422, 401). OpenAPI에서 상태값이 그냥 `string`이다 | 형식을 하나로 맞추고 `Literal`/Enum으로 선언한다 |
| F-11 | P1 | 프론트 | 숏폼 다운로드 URL에 `Content-Disposition`이 없어 다운로드 대신 새 탭에서 재생된다 | presign GET에 `ResponseContentDisposition=attachment` |
| F-12 | P1 | 보안 | `/docs`와 `/openapi.json`에 내부 API가 노출된다. 비밀값이 일반 `str`이고 `.env.example`의 `WORKER_TOKEN=change-me`는 추측하기 쉽다 | 운영에서 문서를 끄거나 internal을 숨긴다. `SecretStr`로 바꾸고 예시 값은 비워 둔다 |
| F-13 | P2 | 프론트 | CORS 허용 출처가 하나뿐이라 Vercel 프리뷰가 막힌다. 설정값 끝에 `/`가 있으면 운영 출처도 막힌다. 쿠키를 쓰지 않는데 `allow_credentials=True`다 | 출처 목록이나 정규식, 끝의 `/` 제거, credentials 끄기 |
| F-14 | P2 | 프론트 | 같은 요청을 다시 보내면 409만 온다. 생성을 두 번 누르면 프로젝트가 두 개 생긴다 | 이미 목표 상태면 200을 돌려주거나, 409를 받으면 프론트가 GET으로 다시 읽도록 합의한다 |
| F-15 | P2 | 프론트 | 자막 확정에서 같은 id를 여러 번 보내면 마지막 값만 반영되고, 빈 텍스트의 의미도 정해져 있지 않다 | 중복 id를 거부하고 의미를 문서화한다 |
| F-16 | P2 | 프론트 | `failure_reason`에 작업자 오류 원문(내부 경로 포함)이 그대로 노출된다 | `failure_code`를 두고 원문은 로그에만 남긴다 |
| F-17 | P2 | 작업자 | 재시도에 대기 시간(backoff)이 없다. 실패한 작업이 곧바로 큐 맨 앞으로 돌아온다 | `available_at` 컬럼 |
| F-18 | P2 | 작업자·아키텍트 | 숏폼 개수(기획 2~5개)와 길이(15~60초)를 검증하지 않는다. 인물 합치기·나누기(기획 3장)도 범위에서 빠져 있다 | 기준을 정하면 도메인에서 검증한다. 합치기·나누기는 범위를 다시 결정한다 |
| F-19 | P2 | 아키텍트 | 결과 반영이 kind별 if/elif 분기다(다형성 규칙과 어긋남). 지금은 종류가 4개라 허용 | 종류가 늘어나면 kind별 핸들러 dict로 바꾼다 |
| F-20 | 기록 | 보안 | 사용자가 고친 자막이 그대로 LLM 작업 payload로 간다 | 프롬프트 인젝션 방어는 작업자 쪽 책임으로 명시한다 |

## 7. 참고

- 설계 계약: `docs/design/backend-editing.md`. 수정하면서 바뀐 시그니처(`presign_put`의 `content_length`, 검증 규칙, `Job.ensure_owned_by`)도 반영했다.
- QA 재현 스크립트는 세션 임시 폴더에만 있고 저장소에는 넣지 않았다. 재현된 결함은 모두 저장소 테스트로 옮겼다.
- 테스트를 실행할 때 `StarletteDeprecationWarning`(httpx 관련) 경고가 1건 나온다. 동작에는 영향이 없다.

## 8. 2차 결론

**병합 가능.** 1차 후속 과제 F-1~F-20 중 F-5(프로젝트 목록 API)와 F-14 일부, F-18의 인물 합치기·나누기 범위 결정만 남았다(10장). 2차 QA에서 critical·major는 나오지 않았다. 코드 리뷰의 critical 1건(읽기 전용 MCP 우회)과 스모크 테스트에서 찾은 500 1건은 이번에 고쳤다.

## 9. 2차에서 바뀐 것

### 9.1 1차 후속 과제 반영 (QA 2차 아키텍트가 하나씩 다시 확인)

| ID | 상태 | 반영 내용 |
| --- | --- | --- |
| F-1 | 완료 | `backend/scripts/setup_r2_bucket.py`(CORS·수명주기, `--dry-run`) |
| F-2 | 완료, **사람 승인 필요** | `docs/spec/editing-worker-contract.md`, `edl.schema.json`, `job-results.schema.json`. `tests/pure/editing/test_contracts.py`가 pydantic 모델과 키를 대조한다 |
| F-3 | 완료 | heartbeat 응답에 새 `source_url` |
| F-4 | 완료 | `StorageUnavailable` 503, CORS 안쪽의 CatchAll 미들웨어가 500도 JSON과 CORS 헤더로 |
| F-5 | 일부 | 업로드 URL 재발급(`POST /{id}/upload-url`), 재시도(`POST /{id}/retry`). 프로젝트 목록 API는 없음 |
| F-6 | 완료 | 리스 만료 후에도 아직 아무도 가져가지 않았으면 같은 작업자 허용, complete 재전송은 204 |
| F-7 | 완료 | 프로젝트 조회 때도 만료·소진 작업을 정리 |
| F-8 | 완료 | complete 때 산출물을 `head`로 확인 |
| F-9 | 완료 | 본문 상한 미들웨어(공개 1MiB, 내부 16MiB), edits·EDL 상한. 속도 제한은 Cloudflare 몫으로 남김 |
| F-10 | 완료 | 오류 본문 `{"error", "detail"}` 하나로, 상태값은 `Literal` |
| F-11 | 완료 | 다운로드 URL에 `Content-Disposition: attachment` |
| F-12 | 완료 | `expose_docs`, internal 경로 문서 숨김, `SecretStr`, 예시 토큰 비움 |
| F-13 | 완료 | 출처 여러 개·정규식, 끝의 `/` 제거, credentials 끔 |
| F-14 | 일부 | 업로드 완료·주인공 선택 재전송은 200. 생성 두 번, 자막 확정 재전송은 그대로(10장 G-5) |
| F-15 | 완료 | 중복 segment_id 422, 빈 텍스트 = 자막 삭제로 문서화 |
| F-16 | 완료 | `failure_code`·고정 문구, 원문은 `Job.last_error`에만 |
| F-17 | 완료 | `available_at` 컬럼, `retry_backoff_seconds × 시도 횟수` |
| F-18 | 일부 | 숏폼 1~20개·180초 이하로 결정. 인물 합치기는 주인공 여러 명 선택으로, 나누기는 범위 밖 |
| F-19 | 완료 | 결과 반영을 kind별 핸들러 dict로 |
| F-20 | 기록 | 작업자 계약에 명시 |

마이그레이션 `2026_12_03_1413-d99d9e2ae865_editing_follow_ups.py`가 추가됐다(`available_at`, `protagonist_person_ids`, `failure_code`, `failed_stage`).

### 9.2 QA 2차 (페르소나 4명, 각자 전용 DB)

critical·major 0건. 고친 것은 모두 실패하는 테스트를 먼저 썼다.

| # | 출처 | 지적 | 조치 |
| --- | --- | --- | --- |
| 1 | 스모크 | R2 설정이 비면 `create_r2_client`가 `ValueError`를 내서 **모든 프로젝트 API가 500**(없는 프로젝트 조회도) | `UnconfiguredObjectStorage`: 저장소가 실제로 필요할 때만 503. Docker 이미지로 다시 실행해 `/health` 200, 없는 프로젝트 404, 생성 503 확인 |
| 2 | 작업자 | `"10"`, `true`가 EDL·결과의 숫자로, `"yes"`·`1`이 불리언으로 통과(JSON Schema와 불일치) | 초·좌표·불리언 필드 strict, `version`의 `true` 거부 |
| 3 | 아키텍트 | 마이그레이션 전부터 실패였던 행(`failed_stage` NULL)에 retry하면 500 | `InvalidStateTransition`(409) |
| 4 | 보안 | 토큰 없는 요청도 internal 경로에서 16MiB 본문을 끝까지 파싱 | 큰 상한은 `X-Worker-Token`이 맞을 때만 |
| 5 | 보안 | `repr(Settings)`에 DB 비밀번호 | `database_url`을 repr에서 뺌 |
| 6 | 보안 | docker-compose가 DB를 모든 인터페이스에 엶 | `127.0.0.1:5432`로 |
| 7 | 프론트 | 실패 단계를 문장에서 파싱해야 함 | 응답에 `failed_stage` |
| 8 | 아키텍트 | 테스트 공백: `active_for_project`의 잠금, 주인공 순서만 다른 재전송, 끝난 프로젝트의 `fail_project` 가드를 빼도 통과 | 테스트 3개 추가. 각각 해당 코드를 지운 변이로 실패하는 것을 확인한 뒤 원복 |
| 9 | 아키텍트 | 생성자 들여쓰기만 바뀐 diff | 원래대로 |

작업자 계약에 추가: `worker_id`는 프로세스마다 고유해야 한다(같은 id로 재시작하면 이전 시도의 늦은 complete를 구분하지 못함), complete 재전송은 본문을 비교하지 않고 첫 결과만 반영, internal 큰 상한은 토큰이 맞을 때만.

### 9.3 코드 리뷰 (독립 리뷰 에이전트, 1차 이후 diff 전체)

| # | 심각도 | 지적 | 조치 |
| --- | --- | --- | --- |
| 1 | critical | 읽기 전용 Postgres MCP가 `COMMIT; DELETE ...`처럼 여러 문장을 보내면 읽기 전용 트랜잭션을 벗어나 개발 DB에 쓸 수 있었다(재현됨) | `prepare=True`로 확장 프로토콜(한 문장만), 접속 옵션 `default_transaction_read_only=on`·`statement_timeout`. 같은 공격이 `SyntaxError`, 단순 DELETE가 `ReadOnlySqlTransaction`, 6초 쿼리가 `QueryCanceled`, 행 수 그대로임을 확인 |
| 2 | minor | 편집 후 훅이 심볼릭 링크 경로에서 검사를 조용히 건너뜀 | 루트도 `resolve()` |
| 3 | minor | 마이그레이션 보호 훅이 staged만 된 새 리비전도 막음 | `git cat-file -e HEAD:<경로>`로 커밋된 것만 |
| 4 | minor | 이미지 빌드가 겹치면 오래된 커밋이 `latest`를 덮을 수 있음 | 워크플로 `concurrency`로 차례 실행 |
| 5 | minor | claim의 `kinds: []`가 조용히 작업을 영영 못 받음 | 422 |
| 6 | minor | heartbeat 중 저장소 장애면 리스 연장도 롤백됨 | 그대로 둠(10장 G-9) |

잠금 순서(Job → Project), `populate_existing`, 리스·재시도 조건, 마이그레이션 데이터 이전, 토큰 검사, CI 구성은 문제없다고 확인했다.

### 9.4 CI/CD

- `.github/workflows/ci.yml`: 모든 PR과 main push에서 Postgres 16 서비스를 띄우고 `./scripts/check.sh`(문서 그래프, 백엔드 테스트, 프론트 타입)를 실행한다. 같은 브랜치의 이전 실행은 취소한다.
- `.github/workflows/backend-image.yml`: main push의 CI가 성공하면 백엔드 이미지를 `ghcr.io/<owner>/short-form-ai-backend`에 `latest`와 커밋 SHA 태그로 올린다.
- `.github/pull_request_template.md`: 변경 요약, 검증, 체크리스트.
- **머지 전 필수 검사는 아직 강제되지 않는다.** 비공개 저장소의 브랜치 보호는 GitHub Pro 이상이나 공개 저장소에서만 쓸 수 있다(API가 403). 그 전까지는 PR의 CI 결과를 보고 사람이 머지한다.

### 9.5 개발 도구 (Claude Code)

- 훅(`.claude/settings.json`): 편집 전에 `backend/apps/_template/`과 커밋된 마이그레이션 수정을 막는다. 편집 후에는 백엔드 `.py`면 `pytest tests/architecture`, `.md`면 문서 링크 검사를 돌리고 실패하면 알린다.
- 스킬(`.claude/skills/`): `backend-dev`(로컬 실행·테스트), `db-migration`(마이그레이션 작성·검증), `new-bc`(BC 추가).
- MCP(`.mcp.json`, 팀 공유): `postgres`(`harness/tools/postgres_readonly_mcp.py`, 조회 전용, SELECT 권한만 있는 역할 `app_readonly`로 접속), `context7`(라이브러리 문서), `cloudflare-bindings`. 각자 `/mcp`에서 승인해야 쓸 수 있다.

## 10. 남은 과제 (2차)

| ID | 우선 | 출처 | 내용 | 제안 |
| --- | --- | --- | --- | --- |
| G-1 | P1 | 보안 | `/retry` 횟수 제한이 없어 UUID만 알면 작업자 자원을 계속 쓰게 할 수 있다 | 프로젝트별 재시도 상한, Cloudflare 속도 제한 |
| G-2 | P1 | 프론트 | OpenAPI의 422 스키마가 실제 본문(`{error, detail}`)과 다르고 404·409·503이 선언되지 않았다 | `ErrorResponse` 모델과 라우터 `responses=` |
| G-3 | P1 | 프론트 | 프로젝트 목록 API가 없다(F-5 나머지) | 인증 도입과 함께 |
| G-4 | P2 | 작업자 | 자막·리프레임 시간이 출력 길이(cut 합)를 넘어도 받는다 | 422로 거부하거나 렌더러가 자른다고 계약에 명시 |
| G-5 | P2 | 프론트 | 생성 두 번 → 프로젝트 두 개, 자막 확정 재전송 → 409 | 프론트 버튼 잠금과 "409면 GET" 합의, 또는 `Idempotency-Key` |
| G-6 | P2 | 아키텍트 | 프로젝트 조회가 running 작업 행을 매번 잠근다(폴링 중 heartbeat·complete가 잠깐 기다림) | 만료·소진 조건을 SQL에 넣어 대상만 잠근다 |
| G-7 | P2 | 아키텍트 | `retry_backoff_seconds`, `max_shorts`, `max_short_seconds`가 env와 연결되지 않았다 | 바꿀 필요가 생기면 `Settings`에 추가 |
| G-8 | P2 | 프론트 | 준비 전 상태에서도 자막·숏폼 조회가 200 빈 목록 | `status`를 먼저 보라고 프론트 계약에 명시 |
| G-9 | P2 | 코드 리뷰 | heartbeat 중 저장소 장애면 리스 연장도 롤백 | 장애가 리스보다 길어지면 `source_url`을 선택값으로 |
| G-10 | P2 | 코드 리뷰 | MCP 조회 전용 보장은 연결 옵션 수준이다 | SELECT 권한만 있는 DB 역할로 접속 |
| G-11 | nit | 보안 | 오류 문구에 입력값이 되돌아옴, 공개 요청 모델은 모르는 키 허용, `FRONTEND_BASE_URL`의 `*` 미검사 | 고정 문구, `extra="forbid"`, `*` 거부 |

## 11. 2차 실행한 검증

| 명령 / 절차 | 결과 |
| --- | --- |
| `./scripts/check.sh` | exit 0. 백엔드 332 passed, 문서 그래프·프론트 타입 통과 |
| 변이 확인 3건(잠금 제거, 주인공 비교의 `sorted` 제거, `fail_project` 가드 제거) | 각각 새 테스트 1건 실패 → 원복 후 통과 |
| Docker 이미지 빌드 + 실행(R2 설정 없음) | `/health` 200, 없는 프로젝트 404, 생성 503 |
| MCP 우회 재현 스크립트(세션 임시 폴더) | 수정 전 행 삭제됨(리뷰 에이전트), 수정 후 차단 |
| 훅 직접 실행 | 커밋된 마이그레이션 거부, 커밋 전 새 리비전 허용, 백엔드 편집 후 검사 exit 0 |
| QA 2차 프로브 | 저장소에 남긴 파일 없음(`git status`), 프로브는 세션 임시 폴더에만 |

**미검증**: GitHub Actions 실제 실행(이 문서를 커밋하면서 처음 돈다), 실제 R2와 브라우저 업로드, 부하 테스트.

## 12. 3차 반영 (2026-12-04)

10장의 G-1~G-11을 모두 반영했다. G-3(프로젝트 목록 API)은 로그인과 함께 다음 작업으로 미뤘다. 결정은 사용자가 내렸고, 각 항목은 서브에이전트가 별도 작업 공간에서 테스트를 먼저 쓰고(실패 확인) 구현했다.

| ID | 반영 내용 |
| --- | --- |
| G-1 | 사용자 재시도는 프로젝트마다 3번(`max_project_retries`). 넘으면 429 `RetryLimitExceeded`. 마이그레이션 `99917b27a5e2`(`retry_count`). 프로젝트 응답에 `retries_left`를 넣어 실패 화면이 처음부터 다시 시도 버튼을 숨긴다 |
| G-2 | `ErrorResponse`·`ValidationErrorResponse`를 두고 공개 라우트마다 실제 오류 코드를 `responses=`로 선언했다 |
| G-4 | 자막·스티커의 `end`와 리프레임 `t`가 출력 길이(cut 합)를 넘으면 422. 같은 값과 1e-6초 오차는 허용 |
| G-5 | 프론트가 상태를 바꾸는 요청 중 버튼을 잠그고 409면 프로젝트를 다시 읽는다. 업로드 재시도는 프로젝트를 새로 만들지 않고 업로드 URL만 다시 받는다 |
| G-6 | 프로젝트 조회는 리스가 만료되고 시도가 소진된 작업 행만 잠근다 |
| G-7 | `RETRY_BACKOFF_SECONDS`, `MAX_SHORTS`, `MAX_SHORT_SECONDS`를 환경 변수로 연결했다. `max_shorts` 기본값은 기획서(2~5개)에 맞춰 20에서 5로 낮췄다 |
| G-8 | 준비 전 자막·숏폼 조회는 200 빈 목록 그대로 두고, 클라이언트가 `status`를 먼저 본다고 `docs/design/frontend-screens.md`와 `frontend/contracts/editing.ts`에 적었다 |
| G-9 | heartbeat에서 원본 URL 발급이 저장소 장애로 실패해도 리스는 연장하고 `source_url`은 null. R2 어댑터는 presign의 boto 오류도 `StorageUnavailable`로 바꾼다 |
| G-10 | 개발 DB에 SELECT만 가능한 `app_readonly` 역할을 만들고(`backend/docker/initdb/02-create-readonly-role.sql`, 기존 볼륨은 `backend/scripts/apply_readonly_role.sh`) Postgres MCP가 이 역할로 접속한다 |
| G-11 | 공개 경로 오류 문구에서 입력값을 뺐고, 공개 요청 모델은 모르는 키를 거부하며, `FRONTEND_BASE_URL`에 `*`를 넣으면 설정 오류다. 작업자 내부 API 문구는 디버깅용으로 그대로 둔다 |

함께 반영한 것: 기획서 문구 3건(BC를 `editing` 하나로, 작업자 결과 API `/complete`·`/fail`, 상태 `awaiting_upload`)을 `docs/plans/planA.md`에 맞췄다. 작업자 LLM 단계(`worker/llm/`, Claude Code 헤드리스, MCP·도구 없음)를 새로 만들었다(`docs/design/worker-llm.md`).

| 명령 / 절차 | 결과 |
| --- | --- |
| 통합 후 `TEST_DATABASE_URL=…/app_integ_test scripts/check.sh` | exit 0. 문서 27개 통과, 백엔드 361 passed, 작업자 31 passed·1 skipped(실제 API를 부르는 live 테스트), 프론트 타입 통과 |
| `app_readonly`로 쓰기 시도(G-10 에이전트) | INSERT·UPDATE·DELETE·TRUNCATE·CREATE·DROP 모두 거부, SELECT는 성공 |

**미검증**: 실제 Claude API를 부르는 작업자 live 테스트(API 키 없음, 비용 발생), 브라우저에서 실패 화면의 `retries_left` 표시.
