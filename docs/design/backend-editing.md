# 백엔드 설계: editing BC

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 출처: `docs/plans/planA.md` 5장(시스템 구조)과 5.1(핵심 계약). AI 모델 선정과 작업자(`worker/`) 구현은 범위 밖이다.
> 이 문서는 구현 에이전트가 따르는 계약이다. 이름·시그니처를 바꾸려면 이 문서를 먼저 고친다.

## 1. 범위

- 포함: 영상 업로드(R2 presigned), 프로젝트 상태 머신, 주인공 선택, 자막 검토, 숏폼 목록·다운로드 URL, Postgres 작업 큐, 작업자용 내부 API(작업 받기·리스 연장·완료·실패·산출물 URL).
- 제외: AI 모델, 렌더러, 작업자 코드, 사용자 계정·인증, 멀티파트 업로드, 스타일 재선택 후 재렌더.

## 2. BC 결정

기획서의 `media`·`editing` 두 BC 대신 **`editing` 하나**로 시작한다. 업로드 완료가 곧 첫 작업 생성이라 둘로 나누면 같은 프로세스 안에서 BC 간 HTTP 어댑터가 필요해진다. 두 번째 사용처가 생기면 그때 나눈다.

Aggregate 두 개:
- `Project`(루트): 업로드 영상 하나와 그 편집 결과. 인물·자막·숏폼은 값 객체로 Project 안에 둔다.
- `Job`(루트): 작업자가 처리할 작업 하나. `project_id`로만 Project를 참조한다.

## 3. 상태 머신

### Project

```
awaiting_upload ─complete_upload→ uploaded ─(즉시)→ preprocessing
preprocessing ─preprocess 결과→ awaiting_protagonist
awaiting_protagonist ─주인공 선택→ analyzing
analyzing ─analyze 결과─┬─ speech → awaiting_transcript_review ─자막 확정→ planning
                        └─ silent → planning
planning ─plan 결과→ rendering ─render 결과→ done
(done, failed 제외 모든 상태) ─fail→ failed
```

상태가 맞지 않는 동작은 `InvalidStateTransition`(HTTP 409).

### Job

```
queued ─claim→ running ─succeed→ succeeded
running ─fail(retryable, attempts < max)→ queued
running ─fail(그 외)→ failed            → Project도 failed
running ─리스 만료 + attempts < max→ 다른 작업자가 claim 가능
running ─리스 만료 + attempts >= max→ failed(claim 호출 때 정리)  → Project도 failed
```

작업 종류와 다음 동작:

| kind | 생성 시점 | payload(생성 시 스냅숏) | 완료 결과 | 완료 후 |
| --- | --- | --- | --- | --- |
| `preprocess` | 업로드 완료 | `{}` | `media_kind`, `persons[]` | awaiting_protagonist |
| `analyze` | 주인공 선택 | `media_kind`, `protagonist_person_id`, `blur_enabled` | `transcript[]`(silent는 빈 목록) | speech: 자막 검토 대기 / silent: plan 작업 생성 |
| `plan` | 자막 확정 또는 silent 분석 완료 | `media_kind`, `transcript[]` | `shorts[]`(EDL 포함) | render 작업 생성 |
| `render` | plan 완료 | `protagonist_person_id`, `blur_enabled`, `shorts[]` | `outputs[]` | done |

## 4. 코드 계약 (`backend/apps/editing`)

### domain/value_objects/statuses.py
`StrEnum` 다섯 개: `ProjectStatus`(위 상태 이름 그대로), `MediaKind`(`speech`, `silent`), `SubtitleStyle`(`full_subtitle`, `highlight`), `JobKind`(`preprocess`, `analyze`, `plan`, `render`), `JobStatus`(`queued`, `running`, `succeeded`, `failed`).

### domain/value_objects (frozen dataclass, 생성 시 검증)
- `person.py`: `Person(person_id: str, thumbnail_name: str)`
- `transcript.py`: `TranscriptSegment(segment_id: str, start: float, end: float, text: str)`. start·end는 유한한 수, `0 <= start < end`.
- `short.py`: `Short(short_id: str, index: int, title: str, style: SubtitleStyle, start: float, end: float, edl: Mapping[str, Any], output_name: str | None = None)`. start·end는 유한한 수, `0 <= start < end`. `with_output(name) -> Short`.
- `artifact_name.py`: `validate_artifact_name(name: str) -> str`. 허용: `^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$`, 200자 이하, `..` 금지. 위반 시 `InvalidArtifactName`.

검증 실패는 모두 `domain/errors.py`의 오류로 던진다.

### domain/errors.py
`EditingError(Exception)`를 기반으로 `ProjectNotFound`, `JobNotFound`, `InvalidStateTransition`, `InvalidUpload`, `UploadIncomplete`, `UnknownPerson`, `UnknownSegment`, `InvalidJobResult`, `LeaseLost`, `InvalidArtifactName`, `InvalidValue`.

### domain/entities/project.py — `Project`
상태는 `_` 접두 속성에 두고 읽기 전용 property로만 공개한다. 바꾸는 길은 아래 메서드뿐이다. 생성자는 `create()`와 ORM 매퍼(복원)만 쓴다.

```python
Project.create(*, project_id: UUID, filename: str, content_type: str, size_bytes: int,
               max_size_bytes: int, now: datetime) -> Project
    # filename 1~255자, content_type은 ^video/[a-z0-9][a-z0-9.+-]{0,100}$, 0 < size_bytes <= max_size_bytes, 아니면 InvalidUpload
.source_key -> str                     # f"projects/{id}/source"
.artifact_key(name: str) -> str        # f"projects/{id}/artifacts/{validate_artifact_name(name)}"
.mark_uploaded(actual_size: int | None, now)          # awaiting_upload → uploaded, None이거나 크기 불일치면 UploadIncomplete
.start_preprocessing(now)                             # uploaded → preprocessing
.record_preprocessing(media_kind, persons: Sequence[Person], now)  # → awaiting_protagonist, person_id 중복 금지
.select_protagonist(person_id: str | None, blur_enabled: bool, now)  # → analyzing, 없는 person_id면 UnknownPerson
.record_analysis(transcript: Sequence[TranscriptSegment], now)
    # speech → awaiting_transcript_review / silent → planning(transcript는 비어 있어야 함). segment_id 중복 금지
.confirm_transcript(edits: Mapping[str, str], now)   # awaiting_transcript_review → planning, 없는 id면 UnknownSegment, 텍스트만 바꾼다
.record_plan(shorts: Sequence[Short], now)           # planning → rendering, 1개 이상, short_id 중복 금지, index는 순서대로 0..n-1
.record_render(outputs: Mapping[str, str], now)      # rendering → done, 모든 short에 출력이 있어야 함, 없는 short_id면 InvalidValue
.fail(reason: str, now)                               # done·failed가 아니면 → failed
읽기 전용: id, filename, content_type, size_bytes, status, media_kind, persons, protagonist_person_id,
           blur_enabled, transcript, shorts, failure_reason, created_at, updated_at
```

### domain/entities/job.py — `Job`

```python
Job.enqueue(*, job_id: UUID, project_id: UUID, kind: JobKind, payload: Mapping[str, Any],
            max_attempts: int, now) -> Job
.can_be_claimed(now) -> bool       # queued, 또는 running이면서 리스 만료이고 attempts < max_attempts
.is_expired_and_exhausted(now) -> bool
.claim(worker_id: str, now, lease_seconds: int)   # can_be_claimed 아니면 InvalidStateTransition. running, attempts += 1
.ensure_owned_by(worker_id, now)                  # running이고 같은 worker_id이고 리스가 남아 있어야 함, 아니면 LeaseLost
.heartbeat(worker_id, now, lease_seconds)         # ensure_owned_by 후 리스 연장
.succeed(worker_id, now)                           # 같은 조건, → succeeded, 리스 해제
.fail(worker_id, error: str, retryable: bool, now) -> bool  # 같은 조건. 재시도면 queued로 돌리고 True
.expire(now)                                       # is_expired_and_exhausted일 때만 → failed("lease expired")
읽기 전용: id, project_id, kind, status, payload, attempts, max_attempts, worker_id,
           lease_expires_at, last_error, created_at, updated_at
```

`now`는 항상 timezone-aware UTC다.

### app/ports/output
- `project_repository.py`: `ProjectRepository(ABC)` — `add(project)`, `get(project_id, *, for_update: bool = False) -> Project | None`, `save(project)`
- `job_repository.py`: `JobRepository(ABC)` — `add(job)`, `get(job_id, *, for_update: bool = False) -> Job | None`, `save(job)`, `next_claimable(now, kinds: Sequence[JobKind] | None) -> Job | None`(잠금 + SKIP LOCKED, created_at 오름차순), `expired_exhausted(now) -> list[Job]`(잠금 + SKIP LOCKED)
- `object_storage.py`: `ObjectStorage(ABC)` — `presign_put(key, *, content_type: str | None, content_length: int | None, expires_seconds: int) -> str`(값이 있으면 서명에 묶는다), `presign_get(key, *, expires_seconds: int) -> str`, `head(key) -> int | None`(바이트 크기, 없으면 None)
- `clock.py`: `Clock(ABC)` — `now() -> datetime`

### app/dtos (pydantic BaseModel)
- `settings.py`: `EditingSettings(max_upload_bytes: int, presign_expires_seconds: int, job_lease_seconds: int, job_max_attempts: int)`
- `project_dtos.py`: `CreateProjectCommand(filename, content_type, size_bytes)`, `PersonDto(person_id, thumbnail_url)`, `ProjectDto(id, filename, content_type, size_bytes, status, media_kind | None, persons, protagonist_person_id | None, blur_enabled, failure_reason | None, created_at, updated_at)`, `CreatedProjectDto(project: ProjectDto, upload_url: str, upload_headers: dict[str, str])`, `SelectProtagonistCommand(project_id, person_id | None, blur_enabled)`, `TranscriptSegmentDto(segment_id, start, end, text)`, `SegmentEdit(segment_id, text)`, `ConfirmTranscriptCommand(project_id, edits: list[SegmentEdit])`, `ShortDto(short_id, index, title, style, start, end, download_url | None)`
- `job_dtos.py`: `ClaimJobCommand(worker_id: str(1~100자), kinds: list[str] | None)`, `ClaimedJobDto(job_id, project_id, kind, attempt, payload: dict, source_url, lease_expires_at)`, `JobWorkerCommand(job_id, worker_id)`, `JobLeaseDto(job_id, lease_expires_at)`, `CompleteJobCommand(job_id, worker_id, result: dict)`, `FailJobCommand(job_id, worker_id, error: str(1~2000자), retryable: bool)`, `ArtifactUrlsCommand(job_id, worker_id, put: list[str], get: list[str])`(합계 50개 이하), `ArtifactUrlsDto(put: dict[str, str], get: dict[str, str])`
- `text.py`: `Text` — NUL(`\x00`)을 거부하는 문자열 타입. 요청 schema의 filename, 자막 수정 text, worker_id, error와 작업 결과 문자열에 쓴다.
- `job_results.py`: 작업 종류별 결과 형식. `PreprocessResult(media_kind: Literal["speech","silent"], persons: list[{person_id, thumbnail_name}])`, `AnalyzeResult(transcript: list[{segment_id, start, end, text}] = [])`, `PlanResult(shorts: list[{short_id, title, style, start, end, edl: dict}])`, `RenderResult(outputs: list[{short_id, output_name}])`. 파싱 실패는 `InvalidJobResult`로 바꾼다. person의 thumbnail_name과 output_name은 `validate_artifact_name`을 통과해야 한다. 모든 결과 모델은 알 수 없는 키와 inf·nan을 거부한다(`extra="forbid"`, `allow_inf_nan=False`). person_id·segment_id·short_id는 1~100자, title은 200자 이하, text는 2000자 이하. 문자열에 NUL(`\x00`)이 있으면 거부한다. edl은 inf·nan·NUL 없이 JSON으로 직렬화되어야 한다.

### app/ports/input (ABC, 메서드는 `execute` 하나)
- `project_use_cases.py`: `CreateProject(cmd) -> CreatedProjectDto`, `CompleteUpload(project_id) -> ProjectDto`, `GetProject(project_id) -> ProjectDto`, `SelectProtagonist(cmd) -> ProjectDto`, `GetTranscript(project_id) -> list[TranscriptSegmentDto]`, `ConfirmTranscript(cmd) -> ProjectDto`, `ListShorts(project_id) -> list[ShortDto]`
- `worker_use_cases.py`: `ClaimJob(cmd) -> ClaimedJobDto | None`, `HeartbeatJob(cmd) -> JobLeaseDto`, `CompleteJob(cmd) -> None`, `FailJob(cmd) -> None`, `IssueArtifactUrls(cmd) -> ArtifactUrlsDto`

### app/use_cases
- `project_use_cases.py`: 위 7개 구현. 이름은 포트 이름 + `Service`(예: `CreateProjectService`). 생성자는 필요한 포트와 `EditingSettings`만 받는다.
  - 업로드 URL: `presign_put(source_key, content_type=project.content_type, content_length=project.size_bytes)`, `upload_headers={"Content-Type": content_type}`(Content-Length는 브라우저가 실제 크기로 보낸다).
  - 업로드 완료: `get(for_update=True)` → `head(source_key)` → `mark_uploaded` → `start_preprocessing` → preprocess 작업 생성.
  - 인물 썸네일 URL과 숏폼 다운로드 URL은 `presign_get(artifact_key(name))`로 만든다.
- `worker_use_cases.py`: 위 5개 구현.
  - claim: 먼저 `expired_exhausted(now)`의 작업을 `expire` 하고 해당 Project를 `fail` 한다. 그다음 `next_claimable` → `claim` → 저장. `source_url`은 `presign_get(project.source_key)`.
  - complete: Job을 `for_update`로 잠그고 소유 확인 → kind별 결과 파싱 → Project를 `for_update`로 잠그고 `record_*` → 다음 작업 생성(3장 표) → `job.succeed`.
  - fail: `job.fail` 이 False면 Project를 `fail(f"{kind} 작업 실패: {error}")`.
  - artifact URL: running이고 소유한 작업만. 이름은 `project.artifact_key`로 바꿔 presign.
- 작업 생성 공통: `Job.enqueue(job_id=uuid4(), ..., max_attempts=settings.job_max_attempts, now=clock.now())`.

### adapter/outbound
- `orms/project_orm.py`: 테이블 `editing_projects`. 스칼라 컬럼 + JSONB(`persons`, `transcript`, `shorts`). 시간은 `DateTime(timezone=True)`.
- `orms/job_orm.py`: 테이블 `editing_jobs`. `project_id`는 UUID 컬럼(ForeignKey 없음, 같은 BC지만 다른 Aggregate). 인덱스 `(status, created_at)`, `(project_id)`. JSONB `payload`.
- `orm_mappers/`: entity ↔ ORM 양방향 함수.
- `repositories/`: `SqlAlchemyProjectRepository(session)`, `SqlAlchemyJobRepository(session)`. `for_update`는 `with_for_update()`, 큐 조회는 `with_for_update(skip_locked=True)`. commit하지 않는다(flush만 허용).
- `storage/r2_object_storage.py`: `R2ObjectStorage(client, bucket)`. boto3 S3 클라이언트(`endpoint_url`, `region_name="auto"`, signature v4). `head`는 404면 None.
- `clock/system_clock.py`: `SystemClock` — `datetime.now(UTC)`.

### adapter/inbound
- `api/v1/projects_router.py`: prefix `/api/v1/projects`
  - `POST ""` → 201 `CreatedProjectResponse`
  - `POST "/{project_id}/upload-complete"` → 200 `ProjectResponse`
  - `GET "/{project_id}"` → 200 `ProjectResponse`
  - `POST "/{project_id}/protagonist"` body `{person_id: str(100자 이하) | null, blur_enabled: bool = true}` → 200
  - `GET "/{project_id}/transcript"` → 200 `{segments: [...]}`
  - `POST "/{project_id}/transcript/confirm"` body `{edits: [{segment_id, text}]}` → 200 `ProjectResponse`
  - `GET "/{project_id}/shorts"` → 200 `{shorts: [...]}`
- `api/v1/internal_jobs_router.py`: prefix `/api/v1/internal/jobs`, 모든 경로에 작업자 토큰 의존성
  - `POST "/claim"` body `{worker_id, kinds?}` → 200 작업 / 204 없음
  - `POST "/{job_id}/heartbeat"` body `{worker_id}` → 200 `{job_id, lease_expires_at}`
  - `POST "/{job_id}/complete"` body `{worker_id, result}` → 204
  - `POST "/{job_id}/fail"` body `{worker_id, error, retryable=false}` → 204
  - `POST "/{job_id}/artifact-urls"` body `{worker_id, put: [], get: []}` → 200 `{put: {}, get: {}}`
- `api/v1/error_handlers.py`: `register_error_handlers(app)`. 매핑: `ProjectNotFound`·`JobNotFound` 404, `InvalidStateTransition`·`UploadIncomplete`·`LeaseLost` 409, 나머지 `EditingError` 422. 본문 `{"error": 클래스명, "detail": 메시지}`.
- `api/schemas/`: 요청·응답 pydantic 모델. `mappers/`: schema ↔ dto 함수.

### dependencies/editing_dependencies.py
- `get_editing_settings() -> EditingSettings`, `get_object_storage() -> ObjectStorage`(R2, `lru_cache`), `get_clock() -> Clock`
- `require_worker_token(x_worker_token: str | None = Header(None))`: 설정의 `worker_token`이 비어 있거나 `hmac.compare_digest`로 다르면 401.
- 유스케이스마다 `get_<snake_name>(session: SessionDep, ...) -> <입력 포트>` 함수.
- 테스트는 `app.dependency_overrides`로 `get_object_storage`, `get_clock`, `get_editing_settings`, `get_worker_token`(설정의 토큰 값을 돌려주는 함수)을 바꾼다.

### core / main
- `core/matrix/grid_keymaker_secret_manager.py`의 `Settings`에 추가: `r2_endpoint_url: str = ""`, `r2_access_key_id: str = ""`, `r2_secret_access_key: str = ""`, `r2_bucket: str = ""`, `worker_token: str = ""`, `max_upload_bytes: int = 2 * 1024**3`, `presign_expires_seconds: int = 3600`, `job_lease_seconds: int = 1800`, `job_max_attempts: int = 3`. `backend/.env.example`에도 같은 키.
- `main.py`: 두 라우터 등록, `register_error_handlers(app)`.
- `requirements.txt`: `boto3`.

## 5. 테스트

- `tests/pure/editing/`: 엔티티 상태 머신 전체, 값 객체 검증, 유스케이스(가짜 저장소·저장소·시계는 `fakes.py`).
- `tests/integration/editing/`: 저장소(Postgres, SKIP LOCKED로 두 세션이 같은 작업을 받지 않음), API 전체 흐름(speech·silent), 작업자 토큰, 실제 `get_session`으로 저장 후 재조회 1건.
- 마이그레이션: `backend/alembic/versions/`에 autogenerate로 만들고 `command.check`가 통과해야 한다.
