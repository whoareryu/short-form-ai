# 백엔드 설계: editing BC

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 출처: `docs/plans/planA.md` 5장(시스템 구조)과 5.1(핵심 계약). AI 모델 선정과 작업자(`worker/`) 구현은 범위 밖이다.
> 이 문서는 구현 에이전트가 따르는 계약이다. 이름·시그니처를 바꾸려면 이 문서를 먼저 고친다.

## 1. 범위

- 포함: 영상 업로드(R2 presigned, 업로드 URL 재발급, 큰 파일 나눠 올리기), 프로젝트 상태 머신, 주인공 선택(인물 합치기·나누기·되돌리기), 자막 검토, 숏폼 목록·다운로드 URL, 실패 단계 재시도, Postgres 작업 큐(재시도 대기), 작업자용 내부 API(작업 받기·리스 연장·완료·실패·산출물 URL).
- 작업자와의 계약(payload, 결과, 산출물 이름, EDL v0)은 `docs/spec/editing-worker-contract.md`와 `docs/spec/*.schema.json`이 원본이다.
- 제외: AI 모델, 렌더러, 작업자 코드, 로그인·사용자 계정(`identity` BC, `docs/design/identity-auth.md`), 스타일 재선택 후 재렌더. editing은 로그인 사용자 ID(`CurrentUserIdDep`)만 받아 프로젝트를 `owner_id`로 저장하고, 소유자가 아니면 없는 프로젝트처럼 404로 답한다(`_shared.load_project`).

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
awaiting_protagonist ─인물 합치기·나누기·되돌리기(상태 유지)→ awaiting_protagonist
awaiting_protagonist ─주인공 선택(person_ids 0~20개)→ analyzing
analyzing ─analyze 결과─┬─ speech → awaiting_transcript_review ─자막 확정→ planning
                        └─ silent → planning
planning ─plan 결과→ rendering ─render 결과→ done
done ─훅 제목 고침·자막 스타일 바꿈(값이 다를 때)→ rendering(그 숏폼 하나만 다시 렌더, 새 값은 payload에만)
rendering(재렌더) ─render 결과→ done(그 숏폼의 출력·edl·style을 payload 값으로 바꾼다)
rendering(재렌더) ─fail(어떤 code든)→ done(예전 출력·훅 제목·스타일 그대로, rerender_failed_at = now, 재시도 횟수 쓰지 않음)
(done, failed 제외 모든 상태, 재렌더 제외) ─fail(code, stage)→ failed
failed ─retry→ 실패한 단계의 상태(preprocess→preprocessing, analyze→analyzing, plan→planning, render→rendering)
```

진행 중 한도: 진행 중으로 세지 않는 상태(awaiting_upload, awaiting_protagonist, awaiting_transcript_review, done, failed)에서 진행 중(`WORKING_STATUSES`)으로 넘어가는 전이(업로드 완료, 주인공 선택, 자막 확정, 훅 제목 고침, 자막 스타일 바꿈, 재시도)는 그 사용자의 진행 중 프로젝트가 `max_active_projects_per_user`개면 429 `TooManyActiveProjects`이고 상태를 바꾸지 않는다. 같은 요청의 재전송(아래 멱등 처리)은 한도를 보지 않는다. 생성과 이 전이들은 사용자 단위 잠금(`lock_owner`, `pg_advisory_xact_lock`)을 먼저 잡아 같은 사용자의 요청끼리 세는 사이 경쟁이 없다.

상태가 맞지 않는 동작은 `InvalidStateTransition`(HTTP 409). 단, 같은 요청의 재전송은 멱등 처리한다.
- 업로드 완료: awaiting_upload가 아니면 아무것도 하지 않고 현재 프로젝트를 돌려준다.
- 주인공 선택: analyzing 이후(failed 제외)에 같은 person_ids 집합과 blur_enabled·reframe_enabled로 다시 보내면 현재 프로젝트를 돌려준다. 값이 다르면 409.

실패하면 `failure_code`(`job_failed`, `lease_expired`, `worker_unavailable`(사용자 잘못이 아니라 다시 시도 횟수를 쓰지 않고, 횟수를 다 썼어도 다시 시도할 수 있다. `retries_left`는 1 이상), `source_too_long`(작업자가 fail `reason`으로 알림, 다시 시도 불가)), 사용자용 문구 `failure_reason`(`"{stage} 단계 처리에 실패했습니다"` / `"{stage} 단계 처리 시간이 초과되었습니다"` / `"지금 처리 서버가 응답하지 않아요. 잠시 뒤 다시 시도해 주세요"` / `"영상이 너무 길어요. 60분 이하 영상을 올려 주세요"`), `failed_stage`를 남긴다. 작업자 오류 원문은 `Job.last_error`에만 있다.

### Job

```
queued(available_at <= now) ─claim→ running ─succeed→ succeeded
running ─fail(retryable, attempts < max)→ queued(available_at = now + retry_backoff_seconds * attempts)
running ─fail(그 외)→ failed            → Project도 failed
running ─리스 만료 + attempts < max→ 다른 작업자가 claim 가능
running ─리스 만료 + attempts >= max→ failed(claim 또는 프로젝트 조회 때 정리)  → Project도 failed
queued ─available_at + job_queue_timeout_seconds(기본 7200) <= now, 작업자가 살아 있지 않음→ failed("queue timeout", claim 또는 프로젝트 조회 때 정리) → Project도 failed(worker_unavailable)
```

작업자가 살아 있다: 최근 `worker_alive_seconds`(기본 600) 안에 어떤 작업이든 claim됐거나(`last_claimed_at`, `/health`의 `worker_last_claimed_at`과 같은 값) 리스가 남은 running 작업이 있다(긴 작업을 heartbeat로 처리 중). 그때는 줄이 밀린 것이라 대기 기한을 넘긴 queued 작업도 실패시키지 않고 차례를 기다린다.

소유 확인: running이고 worker_id가 같으면 리스가 만료됐어도(다른 작업자가 가져가기 전) heartbeat·complete·fail·artifact-urls를 허용한다. 같은 작업자가 이미 succeeded로 만든 작업의 complete 재전송은 상태를 바꾸지 않고 성공(204)이다.

작업 종류와 다음 동작:

| kind | 생성 시점 | payload(생성 시 스냅숏) | 완료 결과 | 완료 후 |
| --- | --- | --- | --- | --- |
| `preprocess` | 업로드 완료 | `{}` | `media_kind`, `persons[]` | awaiting_protagonist |
| `analyze` | 주인공 선택 | `media_kind`, `protagonist_person_ids`, `blur_enabled` | `transcript[]`(silent는 빈 목록) | speech: 자막 검토 대기 / silent: plan 작업 생성 |
| `plan` | 자막 확정 또는 silent 분석 완료 | `media_kind`, `transcript[]`, `end_card`, `protagonist_person_ids`, `reframe_enabled`, `prompt`(지시 문장이 있을 때만) | `shorts[]`(EDL 포함, 1~`max_shorts`개, 각 출력 길이 `max_short_seconds`초 이하), `prompt_note?`(틀리면 버림) | `prompt_note` 저장(없으면 비움), render 작업 생성 |
| `render` | plan 완료 | `protagonist_person_ids`, `blur_enabled`, `shorts[]` | `outputs[]` | done |
| `compose` | 사진 프로젝트 업로드 완료(사진마다 `head`로 크기 확인) | `prompt`, `photos[]`(`inputs/{n}.{ext}`) | `storyboard`(사진 번호·길이 15~30초 검사, 어기면 `InvalidJobResult`) | 숏폼 `promo-1` 하나(edl = 구성표, 0~영상 길이)로 저장, promo_render 작업 생성 |
| `promo_render` | compose 완료 또는 사진 프로젝트 훅 제목 고침 | `storyboard`, `photos[]` | `outputs[]`(`render`와 같은 형식, `promo-1`) | done |

재시도(`RetryProject`)는 같은 종류의 마지막 작업과 같은 payload로 새 작업을 만든다.

## 4. 코드 계약 (`backend/apps/editing`)

### domain/value_objects/statuses.py
`StrEnum` 일곱 개: `ProjectStatus`(위 상태 이름 그대로), `ProjectKind`(`video`, `photo`), `MediaKind`(`speech`, `silent`), `SubtitleStyle`(`full_subtitle`, `highlight`), `JobKind`(`preprocess`, `analyze`, `plan`, `render`, `compose`, `promo_render`), `JobStatus`(`queued`, `running`, `succeeded`, `failed`), `FailureCode`(`job_failed`, `lease_expired`, `worker_unavailable`, `source_too_long`).

### domain/value_objects (frozen dataclass, 생성 시 검증)
- `person.py`: `Person(person_id: str, thumbnail_name: str)`
- `transcript.py`: `TranscriptSegment(segment_id: str, start: float, end: float, text: str)`. start·end는 유한한 수, `0 <= start < end`.
- `short.py`: `Short(short_id: str, index: int, title: str, style: SubtitleStyle, start: float, end: float, edl: Mapping[str, Any], output_name: str | None = None)`. start·end는 유한한 수, `0 <= start < end`. `with_output(name) -> Short`. edl은 검증된 `Edl`의 `model_dump()`이고 도메인은 해석하지 않는다.
- `post.py`: `Post(title, caption, hashtags=(), body=None, sections=None)`, `PostSection(heading, text)`. 숏폼과 함께 내는 글이고 `Short.post`(없으면 None)에 둔다. 제목 1~40자, 캡션 1~300자, 해시태그 10개 이하·각 1~30자, 본문 1~3000자, 단락 1~10개(소제목 1~40자, 글 1~1000자), NUL 금지. 해시태그는 `#` 없이 저장하고 화면이 붙인다(공백·`#`·제어 문자 Cc 금지, 합성 이모지의 ZWJ는 허용). `Project.edit_post`는 결과 영상이 있는 숏폼(`finished_short`)의 글을 통째로 바꾸고 다시 렌더하지 않는다. 재렌더 결과(`record_render`)는 글을 건드리지 않는다. 형식은 `app/dtos/post.py`의 `PostDto`가 도메인 규칙으로 검사한다. 작업자 결과의 글이 틀리면 `OptionalWorkerPost`가 글만 버리고 경고 로그를 남긴다(계약 4장). 저장은 `editing_projects.shorts` JSONB의 `post` 키라 마이그레이션이 없고, 글이 없으면 키를 두지 않는다
- `artifact_name.py`: `validate_artifact_name(name: str) -> str`. 허용: `^[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)*$`, 200자 이하, `..` 금지. 위반 시 `InvalidArtifactName`.

검증 실패는 모두 `domain/errors.py`의 오류로 던진다.

### domain/errors.py
`EditingError(Exception)`를 기반으로 `ProjectNotFound`, `JobNotFound`, `InvalidStateTransition`, `InvalidUpload`, `UploadIncomplete`, `UnknownPerson`, `UnknownSegment`, `UnknownShort`, `InvalidJobResult`, `LeaseLost`, `InvalidArtifactName`, `InvalidValue`, `RetryLimitExceeded`(사용자 재시도 횟수 초과), `TooManyActiveProjects`, `DailyProjectLimitReached`(사용자 프로젝트 한도), `ServiceBusy`(서비스 전체 진행 중 상한), `StorageUnavailable`(저장소 일시 장애).

### domain/entities/project.py — `Project`
상태는 `_` 접두 속성에 두고 읽기 전용 property로만 공개한다. 바꾸는 길은 아래 메서드뿐이다. 생성자는 `create()`와 ORM 매퍼(복원)만 쓴다.

```python
Project.create(*, project_id: UUID, owner_id: UUID, filename: str, content_type: str, size_bytes: int,
               max_size_bytes: int, now: datetime, training_consent: bool = False, prompt: str | None = None) -> Project
    # filename 1~255자, content_type은 ^video/[a-z0-9][a-z0-9.+-]{0,100}$, 0 < size_bytes <= max_size_bytes, 아니면 InvalidUpload
    # prompt는 숏폼 지시 문장(docs/design/prompt-shorts.md). 앞뒤 공백을 떼고 비면 None(지금과 같은 동작), 500자 초과면 InvalidUpload
.record_plan(shorts, now, prompt_note: PromptNote | None = None)  # planning → rendering. prompt_note는 새 결과로 덮는다(없으면 None)
.prompt_note -> PromptNote | None      # value_objects/prompt_note.py: status(followed|partial|unmet), note 1~200자(공백만·NUL 금지)
.source_key -> str                     # f"projects/{id}/source"
.artifact_key(name: str) -> str        # f"projects/{id}/artifacts/{validate_artifact_name(name)}"
.mark_uploaded(actual_size: int | None, now)          # awaiting_upload → uploaded, None이거나 크기 불일치면 UploadIncomplete
.start_preprocessing(now)                             # uploaded → preprocessing
.record_preprocessing(media_kind, persons: Sequence[Person], now)  # → awaiting_protagonist, person_id 중복 금지
.select_protagonist(person_ids: Sequence[str], blur_enabled: bool, now, reframe_enabled: bool = True) -> bool
    # awaiting_protagonist → analyzing, True. 여러 id = 같은 인물로 합치기. 0~20개, 중복이면 InvalidValue, 없는 id면 UnknownPerson
    # 고른 id가 속한 묶음(merge_persons로 합친 인물)의 원래 id를 모두 protagonist_person_ids에 넣는다(요청 순서, 묶음 안은 목록 순서). 20개 상한은 펼친 수로 센다
    # analyzing 이후(failed 제외)에 펼친 집합·blur·reframe이 같으면 바꾸지 않고 False, 다르면 InvalidStateTransition
.merge_persons(person_ids: Sequence[str], now) -> bool
    # awaiting_protagonist에서만(아니면 InvalidStateTransition). 2명 이상(아니면 InvalidValue), 중복이면 InvalidValue, 없는 id면 UnknownPerson
    # 고른 id가 속한 묶음을 모두 합친다. 대표는 persons 목록에서 가장 앞(가장 오래 나온) 인물이고 나머지는 Person.merged_into = 대표 id
    # 합친 뒤 묶음의 원래 인물이 20명(주인공 상한)을 넘으면 TooManyMergedPersons(그런 묶음은 고를 때 거절돼 이유를 알 수 없으므로 합칠 때 막는다)
    # 이미 한 묶음이면 바꾸지 않고 False. 상태는 그대로이고 updated_at만 바꾼다
.members_of(person_id) -> tuple[Person, ...]   # 대표 인물 묶음의 원래 인물(대표 포함, 목록 순서). 합치지 않은 인물은 자기 자신만
.split_person(track_ids: Sequence[str], now) -> bool
    # awaiting_protagonist에서만. 트랙 목록이 없는 예전 결과면 TracksUnavailable. 빈 목록·중복·두 인물에 걸친 트랙이면 InvalidValue, 없는 트랙이면 UnknownTrack
    # 한 인물의 지금 트랙 일부를 떼어 새 인물 s{n}(split_from = 떼어 낸 인물)을 그 인물 바로 뒤에 만든다. 새 인물은 묶음 밖에 따로 선다
    # 떼는 쪽과 남는 쪽 모두 썸네일 있는 트랙이 하나 이상이어야 한다(InvalidValue). 나눈 인물의 트랙 전부를 다시 보내면(재전송) False
    # 작업자가 만든 인물의 tracks는 바꾸지 않고 나눈 인물이 가져간 트랙을 빼서 계산한다(되돌리기가 순서를 잃지 않게). 나눈 인물의 tracks는 직접 줄인다
.tracks_of(person_id) -> tuple[PersonTrack, ...]   # 지금 트랙. 트랙 목록이 없는 예전 결과는 빈 튜플
.thumbnail_of(person_id) -> str   # 트랙을 떼어 낸 인물은 남은 첫 썸네일 트랙의 것(원래 썸네일이 떼어 낸 얼굴일 수 있다)
.protagonist_targets() -> (person_ids, track_ids)
    # 작업자에게 보낼 주인공. 트랙을 떼어 내지 않은 작업자 인물은 person_id, 나눈 인물·트랙을 떼어 낸 인물은 지금 트랙 id
.reset_persons(now) -> bool   # awaiting_protagonist에서만. 나눈 인물을 지우고 모든 merged_into를 지워 전처리 묶음으로 되돌린다. 바꾼 것이 없으면 False
.record_analysis(transcript: Sequence[TranscriptSegment], now)
    # speech → awaiting_transcript_review / silent → planning(transcript는 비어 있어야 함). segment_id 중복 금지
.confirm_transcript(edits: Mapping[str, str], now)   # awaiting_transcript_review → planning, 없는 id면 UnknownSegment, 텍스트만 바꾼다
    # 빈 텍스트는 세그먼트를 남기고 자막 텍스트만 비운다. 중복 segment_id는 유스케이스가 InvalidValue로 거부한다
.record_plan(shorts: Sequence[Short], now)           # planning → rendering, 1개 이상, short_id 중복 금지, index는 순서대로 0..n-1
.record_render(outputs: Mapping[str, str], now, durations=None, edls=None, styles=None)  # rendering → done, outputs는 1개 이상, 반영한 뒤 모든 short에 출력이 있어야 함(재렌더는 일부만 와도 됨), 없는 short_id면 InvalidValue. edls(작업 payload의 edl)·styles(payload의 style)가 있으면 출력이 온 short의 edl·style을 바꾸고 rerender_failed_at을 지운다
.edit_hook_title(short_id: str, hook_title: str, now) -> Short | None
    # done → rendering, 고친 edl을 담은 Short를 돌려준다(저장된 숏폼은 바꾸지 않는다: 결과 영상과 제목이 늘 맞게). rerender_failed_at을 지운다.
    # 같은 값이면 바꾸지 않고 None. 없는 short_id면 UnknownShort
.edit_subtitle_style(short_id: str, style: SubtitleStyle, now) -> Short | None
    # edit_hook_title과 같은 규칙으로 style만 바꾼 Short를 돌려준다. 영상 프로젝트만(사진은 InvalidStateTransition: promo_render는 style을 쓰지 않는다)
.fail(code: FailureCode, stage: JobKind, now)         # done·failed가 아니면 → failed. failure_reason은 code·stage로 만든 사용자용 문구
    # 재렌더 중(rendering이고 모든 short에 예전 출력이 있음)이면 failed가 아니라 done으로 돌아가고 rerender_failed_at = now만 남긴다
.retry(now, max_retries) -> JobKind                   # failed → failed_stage의 상태, 실패 필드를 비우고 그 단계를 돌려준다. failed_stage가 없으면(마이그레이션 전 행) InvalidStateTransition. retry_count가 max_retries 이상이면 RetryLimitExceeded, 아니면 retry_count += 1
읽기 전용: id, filename, content_type, size_bytes, status, media_kind, persons(합친 인물 포함 전부), visible_persons(merged_into가 없는 대표만), protagonist_person_ids(tuple),
           blur_enabled, transcript, shorts, failure_code, failure_reason, failed_stage, created_at, updated_at
```

### domain/entities/job.py — `Job`

```python
Job.enqueue(*, job_id: UUID, project_id: UUID, kind: JobKind, payload: Mapping[str, Any],
            max_attempts: int, now) -> Job
.can_be_claimed(now) -> bool       # queued이고 available_at <= now, 또는 running이면서 리스 만료이고 attempts < max_attempts
.is_expired_and_exhausted(now) -> bool
.claim(worker_id: str, now, lease_seconds: int)   # can_be_claimed 아니면 InvalidStateTransition. running, attempts += 1
.ensure_owned_by(worker_id)                       # running이고 같은 worker_id(리스 만료는 상관없음), 아니면 LeaseLost(메시지에 현재 상태)
.is_succeeded_by(worker_id) -> bool                # succeeded이고 같은 worker_id. complete 재전송 판정
.heartbeat(worker_id, now, lease_seconds)         # ensure_owned_by 후 리스 연장
.succeed(worker_id, now)                           # 같은 조건, → succeeded, 리스 해제(worker_id는 남긴다)
.fail(worker_id, error: str, retryable: bool, now, *, backoff_seconds: int) -> bool
    # 같은 조건. 재시도면 queued, available_at = now + backoff_seconds * attempts, True
.expire(now)                                       # is_expired_and_exhausted일 때만 → failed("lease expired")
.is_queue_timed_out(now, timeout_seconds) -> bool  # queued이고 available_at + timeout_seconds <= now
.time_out_in_queue(now, timeout_seconds)           # is_queue_timed_out일 때만 → failed("queue timeout")
# claim은 claimed_at(마지막 claim 시각)을 남긴다
읽기 전용: id, project_id, kind, status, payload, attempts, max_attempts, worker_id,
           lease_expires_at, last_error, available_at, created_at, updated_at, claimed_at
```

`now`는 항상 timezone-aware UTC다.

### app/ports/output
- `project_repository.py`: `ProjectRepository(ABC)` — `add(project)`, `get(project_id, *, for_update: bool = False) -> Project | None`, `save(project)`, `list_by_owner(owner_id, *, limit, offset) -> list[Project]`(created_at·id 내림차순), `lock_owner(owner_id)`(트랜잭션이 끝날 때까지 그 사용자 요청을 직렬화, `pg_advisory_xact_lock(사용자 id 앞 8바이트)`), `count_active() -> int`(서비스 전체), `count_active_by_owner(owner_id) -> int`, `count_created_by_owner_since(owner_id, since) -> int`
- `job_repository.py`: `JobRepository(ABC)` — `add(job)`, `get(job_id, *, for_update: bool = False) -> Job | None`, `save(job)`, `next_claimable(now, kinds: Sequence[JobKind] | None) -> Job | None`(`can_be_claimed`와 같은 조건, 잠금 + SKIP LOCKED, (available_at, created_at) 오름차순), `expired_exhausted(now) -> list[Job]`(잠금 + SKIP LOCKED), `latest_for_project(project_id, kind) -> Job | None`(created_at이 가장 늦은 것), `queue_timed_out(now, timeout_seconds) -> list[Job]`·`queue_timed_out_for_project(project_id, now, timeout_seconds) -> Job | None`(대기 기한을 넘긴 queued 작업, 잠금 + SKIP LOCKED), `last_claimed_at() -> datetime | None`, `has_live_lease(now) -> bool`(리스가 남은 running 작업이 있는지), `expired_exhausted_for_project(project_id, now) -> Job | None`(running 중 created_at이 가장 늦은 것이 `is_expired_and_exhausted`면 그것, 그 행만 잠금 + SKIP LOCKED)
- `object_storage.py`: `ObjectStorage(ABC)` — `presign_put(key, *, content_type: str | None, content_length: int | None, expires_seconds: int) -> str`(값이 있으면 서명에 묶는다), `presign_get(key, *, expires_seconds: int, download_filename: str | None = None) -> str`(이름이 있으면 그 이름으로 내려받게 한다), `head(key) -> int | None`(바이트 크기, 없으면 None, 접근할 수 없으면 `StorageUnavailable`)
- `multipart_upload_storage.py`: `MultipartUploadStorage(ABC)` — `start_multipart(key, *, content_type) -> str`(업로드 ID), `presign_upload_part(key, upload_id, part_number, *, content_length, expires_seconds) -> str`(길이를 서명에 묶는다), `complete_multipart(key, upload_id, parts: list[(번호, ETag)])`(업로드 ID가 없으면 아무것도 하지 않고 결과는 `head`로 확인, 파트가 틀리면 `InvalidUpload`), `abort_multipart(key, upload_id)`(없으면 아무것도 하지 않음). 나눠 올리기 유스케이스만 쓰므로 `ObjectStorage`와 나눴다. R2 구현은 두 포트를 함께 구현하고, 조립은 같은 객체를 넘긴다(`get_multipart_storage`)
- `clock.py`: `Clock(ABC)` — `now() -> datetime`

### app/dtos (pydantic BaseModel)
- `settings.py`: `EditingSettings(max_upload_bytes: int, max_photo_bytes: int = 15 * 1024 * 1024, presign_expires_seconds: int, upload_presign_expires_seconds: int = 1800, job_lease_seconds: int, job_max_attempts: int, job_queue_timeout_seconds: int = 7200, worker_alive_seconds: int = 600, retry_backoff_seconds: int = 30, max_shorts: int = 5, max_short_seconds: float = 180, max_active_projects_per_user: int = 3, max_daily_projects_per_user: int = 10, max_active_projects_total: int = 20, max_project_retries: int = 3, upload_part_bytes: int = 16 * 1024 * 1024)`. 파트 크기는 S3·R2 최소(5MiB)보다 크고 실패한 파트를 다시 올리는 양이 작게 16MiB다(5GiB면 320파트)
- `multipart_upload_dtos.py`: `PartUploadDto(part_number, size, upload_url)`, `MultipartUploadDto(upload_id, part_size, parts)`, `UploadedPart(part_number, etag)`, `CompleteMultipartUploadCommand(project_id, owner_id, upload_id, parts)`
- `project_dtos.py`: `CreateProjectCommand(owner_id, filename, content_type, size_bytes)`, `PersonDto(person_id, thumbnail_url, members: list[PersonMemberDto(person_id, thumbnail_url)])`, `ProjectDto(id, filename, content_type, size_bytes, status, media_kind | None, persons, protagonist_person_ids: list[str], blur_enabled, failure_code | None, failed_stage | None, failure_reason | None, retries_left: int, source_url | None, created_at, updated_at)`, `CreatedProjectDto(project: ProjectDto, upload_url: str, upload_headers: dict[str, str])`, `SelectProtagonistCommand(project_id, owner_id, person_ids: list[str], blur_enabled, reframe_enabled: bool = True)`, `MergePersonsCommand(project_id, owner_id, person_ids: list[str])`, `TranscriptSegmentDto(segment_id, start, end, text)`, `SegmentEdit(segment_id, text)`, `ConfirmTranscriptCommand(project_id, edits: list[SegmentEdit])`, `CutDto(start, end)`, `ShortDto(short_id, index, title, style, start, end, hook_title | None, download_url | None, cuts: list[CutDto])`, `EditHookTitleCommand(project_id, owner_id, short_id, hook_title)`, `EditSubtitleStyleCommand(project_id, owner_id, short_id, style: SubtitleStyle)`
- `job_dtos.py`: `ClaimJobCommand(worker_id: str(1~100자), kinds: list[str] | None)`, `ClaimedJobDto(job_id, project_id, kind, attempt, payload: dict, source_url, lease_expires_at)`, `JobWorkerCommand(job_id, worker_id)`, `JobLeaseDto(job_id, lease_expires_at, source_url)`, `CompleteJobCommand(job_id, worker_id, result: dict)`, `FailJobCommand(job_id, worker_id, error: str(1~2000자), retryable: bool, reason: "source_too_long" | None = None)`, `ArtifactUrlsCommand(job_id, worker_id, put: list[str], get: list[str])`(합계 50개 이하), `ArtifactUrlsDto(put: dict[str, str], get: dict[str, str])`
- `text.py`: `Text` — NUL(`\x00`)을 거부하는 문자열 타입. 요청 schema의 filename, 자막 수정 text, worker_id, error와 작업 결과 문자열에 쓴다.
- `edl.py`: `Edl`(EDL v0, `docs/spec/edl.schema.json`과 같은 키). `Cut`, `SubtitleCue`, `StickerCue`, `ReframeKey`. `extra="forbid"`, `allow_inf_nan=False`. cuts는 1개 이상, 시간순, 겹치지 않음. 모든 구간 `0 <= start < end`.
- `job_results.py`: 작업 종류별 결과 형식(`docs/spec/job-results.schema.json`과 같은 키). `PreprocessResult(media_kind: Literal["speech","silent"], persons: list[{person_id, thumbnail_name}])`, `AnalyzeResult(transcript: list[{segment_id, start, end, text}] = [])`, `PlanResult(shorts: list[{short_id, title, style, start, end, edl: Edl}])`(cuts는 숏폼의 start~end 안), `RenderResult(outputs: list[{short_id, output_name}])`. `parse_job_result(model, data)`는 파싱 실패를 `InvalidJobResult`로 바꾼다. person의 thumbnail_name과 output_name은 `validate_artifact_name`을 통과해야 한다. 모든 결과 모델은 알 수 없는 키와 inf·nan을 거부한다(`extra="forbid"`, `allow_inf_nan=False`). 초·좌표·불리언 필드와 EDL `version`은 타입 변환 없이 받는다(strict, JSON Schema와 같게). person_id·segment_id·short_id는 1~100자, title은 200자 이하, text는 2000자 이하. 문자열에 NUL(`\x00`)이 있으면 거부한다.

### app/ports/input (ABC, 메서드는 `execute` 하나)
- `project_use_cases.py`: `CreateProject(cmd) -> CreatedProjectDto`, `CompleteUpload(project_id) -> ProjectDto`, `GetProject(project_id) -> ProjectDto`, `SelectProtagonist(cmd) -> ProjectDto`, `GetTranscript(project_id) -> list[TranscriptSegmentDto]`, `ConfirmTranscript(cmd) -> ProjectDto`, `ListShorts(project_id) -> list[ShortDto]`, `EditHookTitle(cmd) -> ProjectDto`, `RetryProject(project_id) -> ProjectDto`, `IssueUploadUrl(project_id) -> CreatedProjectDto`
- `worker_use_cases.py`: `ClaimJob(cmd) -> ClaimedJobDto | None`, `HeartbeatJob(cmd) -> JobLeaseDto`, `CompleteJob(cmd) -> None`, `FailJob(cmd) -> None`, `IssueArtifactUrls(cmd) -> ArtifactUrlsDto`

### app/use_cases
- `project_use_cases.py`: 위 10개 구현. 이름은 포트 이름 + `Service`(예: `CreateProjectService`). 생성자는 필요한 포트와 `EditingSettings`만 받는다.
  - 업로드 URL: `presign_put(source_key, content_type=project.content_type, content_length=project.size_bytes, expires_seconds=upload_presign_expires_seconds)`(사진 업로드 URL도 같은 만료), `upload_headers={"Content-Type": content_type}`(Content-Length는 브라우저가 실제 크기로 보낸다).
  - 한도 공통(`_shared`): 생성과 진행 중으로 넘어가는 전이는 먼저 `lock_owner(owner_id)`를 잡고 프로젝트를 읽는다. `ensure_can_start_work`(사용자 진행 중 한도)는 전이 직전에, 그 프로젝트가 아직 세지 않는 상태일 때만 부른다. `ensure_can_create_project`는 사용자 진행 중 → 24시간 생성 수 → 서비스 전체 진행 중(`count_active() >= max_active_projects_total`이면 `ServiceBusy`) 순서로 본다. 전체 상한은 사용자마다 잠그므로 서로 다른 사용자의 동시 생성 수만큼 넘칠 수 있다.
  - 업로드 완료: `lock_owner` → `get(for_update=True)` → awaiting_upload가 아니면 현재 프로젝트 반환 → `ensure_can_start_work` → `head(source_key)` → `mark_uploaded` → `start_preprocessing` → preprocess 작업 생성.
  - 조회(`GetProjectService(projects, jobs, storage, clock, settings)`): `expired_exhausted_for_project`가 작업을 돌려주면 claim과 같은 정리(작업 expire, 프로젝트 `fail(lease_expired, kind)`)를 하고, 작업자가 살아 있지 않고(`worker_alive`) 대기 기한을 넘긴 queued 작업이 있으면 `fail(worker_unavailable, kind)`로 정리한 뒤 반환한다. GET이 상태를 바꾸지만 요청 하나가 트랜잭션 하나라 안전하다.
  - 주인공 선택: `select_protagonist`가 False(같은 값 재전송)면 작업을 만들지 않는다.
  - 자막 확정: edits에 같은 segment_id가 두 번 이상 있으면 `InvalidValue`.
  - 재시도(`RetryProjectService(projects, jobs, storage, clock, settings)`): `lock_owner` → `get(for_update=True)` → failed이고 `retries_left > 0`이면 `ensure_can_start_work`(다시 시도할 수 없는 실패는 그 오류가 먼저다) → `retry` → `latest_for_project(id, stage).payload`로 같은 종류 작업 생성.
  - 훅 제목 고치기(`EditHookTitleService(projects, jobs, storage, clock, settings)`): `get(for_update=True)` → `edit_hook_title` → 고친 숏폼이 오면 render 작업 생성. payload는 처음 render와 같은 키이고 `shorts`에 고친 숏폼 하나(고친 edl)만 담는다(`_shared.render_payload`). 사진 프로젝트는 고친 구성표로 promo_render. complete가 payload의 edl을 프로젝트에 반영한다. 응답 `rerender_failed_at`이 재렌더 실패를 알린다(화면 결과 화면 안내 한 줄).
  - 자막 스타일 바꾸기(`EditSubtitleStyleService(projects, jobs, storage, clock, settings)`): 훅 제목 고치기와 같은 흐름(`_rerender_short`)으로 `edit_subtitle_style` → render 작업 하나(고친 `style`, edl은 그대로). complete가 payload의 `style`을 프로젝트에 반영한다.
  - 업로드 URL 재발급(`IssueUploadUrlService(projects, storage, settings)`): awaiting_upload가 아니면 `InvalidStateTransition`. 생성과 같은 presigned PUT.
  - 나눠 올리기(`use_cases/multipart_upload_use_cases.py`, 영상 프로젝트만. 사진이면 `InvalidStateTransition`). 파트 계획은 도메인 `value_objects/upload_parts.py`의 `plan_upload_parts(size_bytes, part_bytes)`: 마지막만 작은 같은 크기 파트, 1만 개를 넘으면 파트를 키운다. 업로드 ID는 DB에 저장하지 않는다(마이그레이션 없음). 다른 키의 업로드 ID는 저장소가 거부하므로 키(`source_key`)가 업로드를 묶는다.
    - 시작(`StartMultipartUploadService`): awaiting_upload만. `start_multipart(source_key, content_type)` 뒤 파트마다 `presign_upload_part`(만료는 `upload_presign_expires_seconds`).
    - URL 다시 받기(`SignUploadPartsService`): awaiting_upload만. 계획 밖 번호는 `InvalidUpload`. 느린 회선에서 30분 만료를 넘기거나 파트를 다시 올릴 때 쓴다.
    - 완료(`CompleteMultipartUploadService(projects, storage, complete_upload, settings)`): awaiting_upload면 파트 번호가 1~N 순서 그대로인지 보고(아니면 `InvalidUpload`) `complete_multipart`를 부른 뒤, 기존 업로드 완료(`CompleteUpload`)에 넘겨 크기 확인과 전처리 작업 생성을 한다. awaiting_upload가 지났으면 바로 업로드 완료에 넘겨 현재 상태를 받는다. 한도(429)로 실패해도 저장소에서는 이미 합쳤으므로, 다시 부르면 저장소는 아무것도 하지 않고 `head`로 이어 간다.
    - 중단(`AbortMultipartUploadService`): `abort_multipart`. 끝나지 않은 업로드는 버킷 수명주기 규칙도 1일 뒤 지운다.
  - 인물 썸네일 URL과 숏폼 다운로드 URL은 `presign_get(artifact_key(name))`로 만든다. 숏폼 다운로드 URL만 `download_filename=f"short-{index + 1}.mp4"`를 넘긴다.
- `worker_use_cases.py`: 위 5개 구현.
  - claim: 먼저 `expired_exhausted(now)`의 작업을 `expire` 하고 해당 Project를 `fail(lease_expired, kind)` 한다. 이어서 작업자가 살아 있지 않으면(`worker_alive`가 거짓) `queue_timed_out(now, job_queue_timeout_seconds)`의 작업을 `time_out_in_queue` 하고 Project를 `fail(worker_unavailable, kind)` 한다. 그다음 `next_claimable` → `claim` → 저장. `source_url`은 `presign_get(project.source_key)`.
  - heartbeat(`HeartbeatJobService(projects, jobs, storage, clock, settings)`): 리스 연장 후 `presign_get(source_key)`로 새 source_url.
  - complete(`CompleteJobService(projects, jobs, storage, clock, settings)`): Job을 `for_update`로 잠금 → `is_succeeded_by`면 그대로 반환 → 소유 확인 → Project를 `for_update`로 잠금 → `JobKind`를 키로 한 핸들러 dict에서 kind별 메서드 호출(결과 파싱, 산출물 확인, `record_*`, 다음 작업 생성) → `job.succeed`.
    - 산출물 확인: preprocess의 `thumbnail_name`, render의 `output_name`을 `storage.head(artifact_key)`로 확인하고 없으면 이름을 적어 `InvalidJobResult`.
    - render 결과: 출력 short_id 집합이 그 작업 payload `shorts`의 short_id 집합과 정확히 같아야 하고(promo_render는 프로젝트 숏폼 `promo-1`), `duration`은 promo_render만 받는다. 어기면 `InvalidJobResult`.
    - plan 제한: 숏폼 1~`max_shorts`개, 출력 길이(`edl.cuts` 길이 합) `<= max_short_seconds`, 아니면 `InvalidJobResult`.
  - fail(`FailJobService(projects, jobs, clock, settings)`): `job.fail(..., backoff_seconds=settings.retry_backoff_seconds)`가 False면 Project를 `fail(job_failed, kind)`. 요청에 `reason`(`source_too_long`)이 있으면 재시도하지 않고 `fail(reason, kind)`. `source_too_long` 실패는 `retry`가 `InvalidStateTransition`이고 `retries_left(max)`가 0이다.
  - artifact URL(`IssueArtifactUrlsService(projects, jobs, storage, settings)`): running이고 소유한 작업만. 이름은 `project.artifact_key`로 바꿔 presign.
- 작업 생성 공통: `Job.enqueue(job_id=uuid4(), ..., max_attempts=settings.job_max_attempts, now=clock.now())`.

### adapter/outbound
- `orms/project_orm.py`: 테이블 `editing_projects`. 스칼라 컬럼(`failure_code`, `failed_stage` 포함) + JSONB(`persons`, `protagonist_person_ids`, `transcript`, `shorts`). 시간은 `DateTime(timezone=True)`.
- `orms/short_feedback_orm.py`(마이그레이션 `b79312b91c8d`, D4 피드백 수집, 2026-12-17):
  - 테이블 `editing_short_feedback`: 기본 키 `(project_id, short_id)`(숏폼마다 소유자의 평가 하나), `rating`(`good`|`bad`), `reasons`(JSONB 문자열 배열), `note`(Text, NULL 허용), `output_name`·`rendered_at`(평가한 렌더), `created_at`, `updated_at`(인덱스, 관리자 최근 목록).
  - 테이블 `editing_short_downloads`: 기본 키 `(project_id, short_id)`, `count`, `first_at`, `last_at`. 한 줄 upsert(`ON CONFLICT DO UPDATE count = count + 1`)로 센다.
  - 두 표 모두 `project_id`가 `editing_projects.id`를 FK `ON DELETE CASCADE`로 가리킨다(같은 BC라 FK를 둔다). 지금은 프로젝트 삭제 흐름이 없지만, 생기면 평가·다운로드 기록도 함께 지워진다.
  - 보관(결정 2026-12-17): `note`는 자유 글이라 개인정보가 들어갈 수 있어 마지막으로 남기거나 고친 시각(`updated_at`)부터 **90일** 뒤 NULL로 비운다. 행과 `rating`·`reasons`는 통계용으로 남는다. 매일 DB 백업 뒤 `backend/scripts/prune_expired_records.py`의 "평가 메모" 단계가 한다(새 타이머 없음). 수집 항목·목적·보관 기간은 개인정보처리방침(`frontend/components/screens/PrivacyScreen.tsx`) 2·3·5절에 적었다.
- `editing_projects.training_consent`(Boolean, 기본 false)·`training_consent_at`·`training_consent_withdrawn_at`(마이그레이션 `34512423060c`, 결정 2026-12-17): 고객 영상과 평가를 AI 개선(평가 세트·학습)에 쓰는 동의. **동의한 프로젝트만** 쓴다. 기존 행은 false. 켜면 `training_consent_at`에 시각을 남기고 `training_consent_withdrawn_at`을 비운다. 끄면 `training_consent_withdrawn_at`에 시각을 남기고 마지막 동의 시각은 기록으로 둔다(`Project.set_training_consent`, 상태와 상관없이 언제든). 평가 세트를 만들 때는 이 값이 true인 프로젝트만 고른다.
- `editing_projects.prompt_note`(JSONB, NULL 허용, 마이그레이션 `5544fafc4333`, 2026-12-18): plan이 숏폼 지시 문장(`prompt`)을 얼마나 따랐는지 `{status, note}`. 지시가 없거나 옛 작업자·기존 행은 NULL. 영상 프로젝트의 지시 문장은 기존 `prompt` 열에 둔다(마이그레이션 없음).
- `orms/job_orm.py`: 테이블 `editing_jobs`. `project_id`는 UUID 컬럼(ForeignKey 없음, 같은 BC지만 다른 Aggregate). `available_at` 컬럼. 인덱스 `(status, available_at, created_at)`, `(project_id)`. JSONB `payload`.
- `orm_mappers/`: entity ↔ ORM 양방향 함수.
- `repositories/`: `SqlAlchemyProjectRepository(session)`, `SqlAlchemyJobRepository(session)`. `for_update`는 `with_for_update()`, 큐 조회는 `with_for_update(skip_locked=True)`. commit하지 않는다(flush만 허용).
- `storage/r2_object_storage.py`: `UnconfiguredObjectStorage()`는 R2 설정(`r2_endpoint_url`, `r2_bucket`)이 비었을 때 쓰며 모든 메서드가 `StorageUnavailable`(503)이다. 저장소가 필요 없는 요청(없는 프로젝트 404 등)은 정상 응답한다. `R2ObjectStorage(client, bucket)`. boto3 S3 클라이언트(`endpoint_url`, `region_name="auto"`, signature v4). `head`는 404면 None, 그 밖의 `ClientError`와 `BotoCoreError`(연결 실패 포함)는 `StorageUnavailable`. `presign_get`은 `download_filename`이 있으면 `ResponseContentDisposition=attachment; filename="..."`를 서명에 넣는다. 합치기(`complete_multipart_upload`)만 따로 만든 클라이언트(`complete_client`, 읽기 80초, 재시도 없음)를 쓴다. 큰 파일은 합치기가 오래 걸리고, Cloudflare 응답 제한(약 100초) 안에 끝나야 하기 때문이다. 실패하면 화면이 합치기를 2번 더 부른다(503·502·504·524). `get_multipart_storage`는 저장소가 나눠 올리기 포트를 구현하지 않으면 `TypeError`다. 나눠 올리기 호출은 `NoSuchUpload`면 아무것도 하지 않고, `InvalidPart`·`InvalidPartOrder`·`EntityTooSmall`은 `InvalidUpload`(422), 그 밖은 `StorageUnavailable`(503)이다.
- `clock/system_clock.py`: `SystemClock` — `datetime.now(UTC)`.

### adapter/inbound
- `api/v1/projects_router.py`: prefix `/api/v1/projects`
  - `POST ""` → 201 `CreatedProjectResponse`. 요청 선택 키 `prompt`(숏폼 지시 문장, 0~500자, NUL이면 422, 앞뒤 공백을 떼고 비면 null)는 만들 때만 받고 응답 `prompt`로 돌려준다. 응답 `prompt_note`(`{status, note}` | null)는 plan 결과의 노트다. 사용자 한도를 넘으면 429: 진행 중 프로젝트가 `max_active_projects_per_user`(기본 3)개면 `TooManyActiveProjects`, 최근 24시간에 만든 프로젝트가 `max_daily_projects_per_user`(기본 10)개면 `DailyProjectLimitReached`(서비스 기준 시간대가 따로 없어 달력 날짜가 아닌 24시간 창이다), 서비스 전체 진행 중 프로젝트가 `max_active_projects_total`(기본 20)개면 `ServiceBusy`(작업자가 한 대라 줄이 감당할 만큼만 받는다). 사진 프로젝트(`POST "/photo"`)도 같다. 화면은 `error` 이름으로 안내 문구를 만든다
    - "진행 중"은 작업자가 처리하고 있거나 처리할 차례인 상태(`WORKING_STATUSES`: uploaded, preprocessing, analyzing, planning, rendering. 사진 프로젝트는 uploaded → planning(compose) → rendering(promo_render)이라 같은 집합)만이다. 업로드 대기(awaiting_upload)와 사용자 선택 대기(awaiting_protagonist, awaiting_transcript_review)는 삭제 API가 없어 멈춘 프로젝트가 사용자를 영구히 막지 않도록 세지 않는다. 24시간 생성 수는 상태와 관계없이 모두 센다
  - `GET ""?limit=20&offset=0` → 200 `ProjectListResponse{projects: [ProjectSummaryResponse], next_offset: int | null}`. 로그인 사용자 것만, `created_at` 내림차순(같으면 `id` 내림차순). `limit` 1~50(기본 20), `offset` 0~100000, 어기면 422. 항목은 `{id, kind, filename, status, failure_code, shorts_count, created_at, updated_at}`. `kind`는 상세 응답과 같은 값(`video | photo | travel | travel_video | vlog`), `shorts_count`는 결과 영상(`output_name`)이 있는 숏폼 수로 `GET /{id}/shorts`에서 `download_url`이 있는 수와 같다. 렌더 전은 0이고 훅 제목 재렌더 중(`rendering`)에도 예전 영상을 센다. 두 값은 프로젝트 행(`kind`, `shorts` JSONB)에서 바로 계산해 추가 쿼리가 없다(2026-12-27, 내 작업 화면용). 다음 쪽이 없으면 `next_offset`은 null. 상태: Claude 결정(사용자가 병렬 진행 지시, 2026-12-11), 앱 첫 화면용(`docs/plans/flutter-app.md` 0단계 3번)
    - 유스케이스 `ListProjects(owner_id, limit, offset) -> ProjectPageDto(items: list[ProjectSummaryDto], next_offset: int | None)`. 저장소 `ProjectRepository.list_by_owner(owner_id, *, limit, offset) -> list[Project]`로 `limit + 1`개를 읽어 다음 쪽이 있는지 안다.
    - 목록은 만료 작업 정리(`GetProject`의 부수 효과)를 하지 않는다. 리스가 끝나 실패할 프로젝트도 상세를 열기 전까지는 처리 중으로 보일 수 있다.
  - `POST "/{project_id}/upload-url"` → 200 `CreatedProjectResponse`(생성 응답과 같은 형식). awaiting_upload가 아니면 409
  - `POST "/{project_id}/upload-complete"` → 200 `ProjectResponse`. 진행 중 한도를 넘으면 429 `TooManyActiveProjects`(주인공 선택·자막 확정·훅 제목 고침·자막 스타일 바꿈·재시도도 같다)
  - 나눠 올리기(화면은 100MB가 넘는 원본에 쓴다. 작은 파일은 위의 PUT 한 번 그대로). 모르는 키는 422, `upload_id`는 1~1024자
    - `POST "/{project_id}/multipart-upload"` → 200 `{upload_id, part_size, parts: [{part_number, size, upload_url}]}`. awaiting_upload가 아니면 409. 파트 n은 파일의 `(n-1)*part_size`바이트부터 `size`바이트이고, 헤더 없이 PUT해 응답 `ETag`를 모은다
    - `POST "/{project_id}/multipart-upload/parts"` body `{upload_id, part_numbers: [int](1~10000개)}` → 200 `{parts}`. 없는 번호는 422 `InvalidUpload`
    - `POST "/{project_id}/multipart-upload/complete"` body `{upload_id, parts: [{part_number(1~10000), etag(1~200자)}](1~10000개)}` → 200 `ProjectResponse`. 파트 1~N을 순서대로 모두 보내야 하고 아니면 422 `InvalidUpload`. 오류는 `upload-complete`와 같다(409 크기 불일치 `UploadIncomplete`, 429 한도). 재전송은 현재 상태
    - `POST "/{project_id}/multipart-upload/abort"` body `{upload_id}` → 204. 없는 업로드여도 204
  - `GET "/{project_id}"` → 200 `ProjectResponse`
  - `POST "/{project_id}/protagonist"` body `{person_ids: [str(1~100자)](20개 이하, 필수), blur_enabled: bool = true}` → 200. 합친 인물을 고르면 응답·작업 payload의 `protagonist_person_ids`는 그 묶음의 원래 id 전부다
  - `POST "/{project_id}/persons/merge"` body `{person_ids: [str(1~100자)](2~20개)}` → 200 `ProjectResponse`. awaiting_protagonist가 아니면 409, 없는 id는 422 `UnknownPerson`, 중복은 422 `InvalidValue`, 합친 묶음의 원래 인물이 20명을 넘으면 422 `TooManyMergedPersons`. 작업을 만들지 않아 진행 중 한도(429)를 보지 않는다. 같은 묶음 재전송은 그대로 200
  - `POST ""` body에 선택 필드 `training_consent: bool`(기본 false, 업로드 화면의 동의 체크). 사진 프로젝트(`POST "/photo"`)에는 아직 없다(화면에 동의 체크가 없어 늘 false)
  - `PUT "/{project_id}/training-consent"` body `{consent: bool}` → 200 `ProjectResponse`. AI 개선 동의를 켜거나 끈다(결과 화면의 스위치). 상태와 상관없이 되고 같은 값이면 바꾸지 않는다. 남의·없는 프로젝트면 404. `ProjectResponse`는 `training_consent`, `training_consent_at`(마지막으로 동의한 시각), `training_consent_withdrawn_at`(철회한 시각, 다시 동의하면 null)을 담는다
  - `POST "/{project_id}/persons/split"` body `{track_ids: [str(1~100자)](1~2000개)}` → 200 `ProjectResponse`. 한 인물(합친 묶음의 구성원도 된다)의 트랙 일부를 떼어 새 인물로 만든다. awaiting_protagonist가 아니면 409 `InvalidStateTransition`, 트랙 목록이 없는 예전 작업자 결과면 409 `TracksUnavailable`, 없는 트랙(인물이 0명인 결과 포함)은 422 `UnknownTrack`, 중복·두 인물에 걸침·한쪽에 썸네일 트랙이 없음은 422 `InvalidValue`. 작업을 만들지 않는다. 같은 요청 재전송은 그대로 200
  - `POST "/{project_id}/persons/reset"` → 200 `ProjectResponse`. 합치고 나눈 인물을 전처리 묶음으로 되돌린다. awaiting_protagonist가 아니면 409
  - 인물 합치기는 JSONB `persons` 안에서만 한다(마이그레이션 없음). 합친 인물은 `{person_id, thumbnail_name, merged_into}`로 남고 응답 `persons`에는 대표만 보인다(썸네일은 대표의 것). 대표마다 `members: [{person_id, thumbnail_url}]`에 묶음의 원래 인물을 대표 포함, 목록 순서로 담는다. 합치지 않은 인물은 자기 자신 하나다. 사용자가 잘못 합친 낯선 얼굴(주인공으로 고르면 블러되지 않는다)을 화면에서 알아보게 하려는 것이다. 작업자는 faces.json의 원래 person_id로 블러·리프레이밍을 정하므로 주인공 id를 원래 id로 펼쳐 보내면 계약을 바꾸지 않아도 된다. 고르지 않은 묶음의 원래 id는 주인공 id에 하나도 들어가지 않아 모두 블러 대상으로 남는다
  - 인물 나누기도 JSONB `persons` 안에서만 한다(마이그레이션 없음). 작업자 인물은 `tracks: [{track_id, thumbnail_name}]`(preprocess 결과의 선택 키, 계약 4장)를 그대로 두고, 나눈 인물은 `{person_id: "s1", thumbnail_name, split_from, tracks}`로 목록에 더해진다. 응답 `members[]`마다 `tracks: [{track_id, thumbnail_url | null}]`(지금 트랙)과 `split_from`을 담는다
  - 블러 안전: `protagonist_person_ids`(DB·응답)는 고른 묶음의 인물 id(나눈 인물 포함)로 남고, 작업 payload는 `protagonist_targets()`로 바꿔 보낸다. 트랙을 떼어 낸 인물의 person_id를 보내면 작업자가 떼어 낸 낯선 트랙과 `near_person_id` 트랙까지 흐리지 않으므로, 그 인물은 남은 트랙 id(`protagonist_track_ids`)로만 보낸다. 나누기·되돌리기는 awaiting_protagonist에서만 되고 주인공 선택은 곧바로 analyzing으로 넘어가므로 선택 뒤 묶음이 바뀌지 않는다. 화면은 합치기와 같이 나누기·되돌리기가 성공하면 바뀐 묶음에 걸린 주인공 선택을 비운다
  - `ProjectResponse`는 `protagonist_person_ids: [str]`, `failure_code`, `failed_stage`(`JobKind` 값 또는 null), `source_url`(원본 presigned GET, `awaiting_upload`에서는 null. 자막 검토 플레이어용)을 포함한다.
  - `POST "/{project_id}/retry"` → 200 `ProjectResponse`. failed가 아니면 409, 프로젝트마다 `max_project_retries`(기본 3)번을 넘으면 429 `RetryLimitExceeded`(영상을 다시 올리라는 문구, `worker_unavailable` 실패의 다시 시도는 세지 않는다). 프로젝트 응답의 `retries_left`가 남은 횟수다
  - 공개 요청 모델은 모르는 키를 422로 거부한다(`extra="forbid"`). 오류 문구는 고정 문구이고 요청 값을 되돌려 주지 않는다.
  - 라우트마다 실제 오류 응답을 `responses=`로 선언한다(`api/schemas/error_schemas.py`): `ErrorResponse{error, detail: str}`, 422는 `ValidationErrorResponse{error, detail: 검증 오류 배열 | str}`
  - `GET "/{project_id}/transcript"` → 200 `{segments: [...]}`
  - `POST "/{project_id}/transcript/confirm"` body `{edits: [{segment_id, text}]}`(5000개 이하) → 200 `ProjectResponse`
  - `GET "/{project_id}/shorts"` → 200 `{shorts: [...]}`. 숏폼마다 EDL의 `hook_title`(없으면 null)과 `cuts: [{start, end}]`(원본 기준, 시간순, EDL에 없으면 `[]`)를 담는다. 몽타주 숏폼은 컷이 여럿이라 `start`~`end`는 걸친 범위일 뿐이고 실제 길이는 컷 길이의 합이다
  - `POST "/{project_id}/shorts/{short_id}/hook-title"` body `{hook_title}`(앞뒤 공백을 뗀 1~40자) → 200 `ProjectResponse`. done이 아니면 409, 없는 short_id면 422 `UnknownShort`
  - `POST "/{project_id}/shorts/{short_id}/style"` body `{style: "full_subtitle" | "highlight"}` → 200 `ProjectResponse`. 그 숏폼만 다시 렌더한다. done이 아니거나 사진 프로젝트면 409, 없는 short_id면 422 `UnknownShort`, 남의·없는 프로젝트면 404. `highlight`는 자막에 `word_times`가 있어야 낱말을 칠한다(없으면 작업자가 풀자막처럼 그린다)
  - `GET "/{project_id}/shorts"`의 숏폼마다 글 `post`(`PostDto` 또는 null)를 담는다(2026-12-18)
  - `PUT "/{project_id}/shorts/{short_id}/post"` body `PostDto{title, caption, hashtags, body?, sections?}` → 200 같은 형식. 글을 통째로 바꾸고 다시 렌더하지 않는다(작업을 만들지 않는다). 결과 영상이 없으면 409, 없는 short_id면 422 `UnknownShort`, 규칙을 어기면 422, 남의·없는 프로젝트면 404
  - 숏폼 평가·다운로드 기록(D4, 2026-12-17). 유스케이스는 `app/use_cases/feedback_use_cases.py`, 저장소 포트는 `ShortFeedbackRepository`·`ShortDownloadLog`. 결과 영상이 있는 숏폼(`Project.finished_short`: done, 또는 재렌더 중이라 예전 영상이 남은 숏폼)만 받는다. 처음 렌더 중·실패·작업 중이면 409 `InvalidStateTransition`, 없는 short_id면 422 `UnknownShort`(훅 제목·스타일과 같다), 남의·없는 프로젝트면 404
    - `PUT "/{project_id}/shorts/{short_id}/feedback"` body `{rating: "good" | "bad", reasons?: [이유](중복 없이), note?: str(300자 이하) | null}` → 200 `ShortFeedbackResponse{rating, reasons, note, updated_at}`. 이유는 `bad_cut`(구간이 어색함), `bad_subtitle`(자막이 틀림), `bad_blur`(블러가 잘못됨), `bad_framing`(화면 구도), `boring`(재미없음), `other`이고 아쉬워요(`bad`)일 때만 고를 수 있다(좋아요에 이유가 있으면 422, 아쉬워요의 이유는 없어도 된다). 메모는 앞뒤 공백을 떼고 비면 null. 다시 보내면 덮어쓴다(upsert, `created_at`은 처음 값). 값은 `domain/value_objects/feedback.py`(`FeedbackRating`, `FeedbackReason`)와 `domain/entities/short_feedback.py`(`ShortFeedback`)가 검사한다
    - 평가에는 그때 숏폼의 `output_name`과 `rendered_at`을 함께 저장한다. 재렌더는 같은 출력 이름(`shorts/{short_id}.mp4`)을 쓰므로 어느 렌더에 대한 평가인지는 `rendered_at`으로 가른다. `rendered_at`은 `Short`의 새 값으로 `record_render`가 출력이 온 숏폼에만 찍는다(`editing_projects.shorts` JSONB, 이 값이 생기기 전 숏폼은 null). 재렌더로 영상이 바뀌어도 평가는 남는다
    - `DELETE "/{project_id}/shorts/{short_id}/feedback"` → 204. 상태와 상관없이 지우고, 없어도 204
    - `POST "/{project_id}/shorts/{short_id}/download"` → 204. 다운로드를 누를 때 화면이 부른다(횟수, 처음·마지막 시각). 다운로드 주소는 `GET /shorts`가 목록을 받을 때마다 새로 서명하므로 그 호출로는 누른 것과 화면을 연 것을 가를 수 없어 따로 둔다
    - `GET "/{project_id}/shorts"`의 숏폼마다 내 평가 `feedback`(`ShortFeedbackResponse` 또는 null)을 담아 화면을 다시 열어도 상태를 보인다(`ProjectResponse`에는 숏폼 목록이 없다)
- `api/v1/internal_jobs_router.py`: prefix `/api/v1/internal/jobs`, 모든 경로에 작업자 토큰 의존성, OpenAPI에서 숨긴다(`include_in_schema=False`)
  - `POST "/claim"` body `{worker_id, kinds?}`(kinds는 `JobKind` 값만, 아니면 422 `ValidationError`) → 200 작업 / 204 없음
  - `POST "/{job_id}/heartbeat"` body `{worker_id}` → 200 `{job_id, lease_expires_at, source_url}`
  - `POST "/{job_id}/complete"` body `{worker_id, result}` → 204
  - `POST "/{job_id}/fail"` body `{worker_id, error, retryable=false, reason=null}`(`reason`은 `source_too_long`만) → 204
  - `POST "/{job_id}/artifact-urls"` body `{worker_id, put: [], get: []}` → 200 `{put: {}, get: {}}`
- `api/v1/error_handlers.py`: `register_error_handlers(app)`. 매핑: `ProjectNotFound`·`JobNotFound` 404, `InvalidStateTransition`·`UploadIncomplete`·`LeaseLost`·`TracksUnavailable` 409, `RetryLimitExceeded`·`TooManyActiveProjects`·`DailyProjectLimitReached`·`ServiceBusy` 429, `StorageUnavailable` 503, 나머지 `EditingError` 422. 본문 `{"error": 클래스명, "detail": 메시지}`.
- `api/schemas/`: 요청·응답 pydantic 모델. `mappers/`: schema ↔ dto 함수. 상태값은 `Literal`로 선언해 OpenAPI에 enum으로 나온다: `ProjectStatusName`, `MediaKindName`, `SubtitleStyleName`, `FailureCodeName`, `FeedbackRatingName`, `FeedbackReasonName`(`project_schemas.py`), `JobKindName`(`job_schemas.py`). inbound는 domain 열거형을 import할 수 없어 값을 복사하고, `tests/pure/editing/test_schema_literals.py`가 열거형과 같은지 검사한다.

### dependencies/editing_dependencies.py
- `get_editing_settings() -> EditingSettings`, `get_object_storage() -> ObjectStorage`(R2, 설정이 비면 `UnconfiguredObjectStorage`, `lru_cache`), `get_clock() -> Clock`
- 유스케이스 조립 함수에 `get_retry_project`, `get_issue_upload_url`이 있다.
- `require_worker_token(x_worker_token: str | None = Header(None))`: 설정의 `worker_token`(`SecretStr`, `get_worker_token`이 `get_secret_value()`로 꺼낸다)이 비어 있거나 `hmac.compare_digest`로 다르면 401.
- 유스케이스마다 `get_<snake_name>(session: SessionDep, ...) -> <입력 포트>` 함수.
- 테스트는 `app.dependency_overrides`로 `get_object_storage`, `get_clock`, `get_editing_settings`, `get_worker_token`(설정의 토큰 값을 돌려주는 함수)을 바꾼다.

### core / main
- `core/matrix/grid_keymaker_secret_manager.py`의 `Settings`에 추가: `r2_endpoint_url: str = ""`, `r2_access_key_id: str = ""`, `r2_secret_access_key: SecretStr = ""`, `r2_bucket: str = ""`, `worker_token: SecretStr = ""`, `max_upload_bytes: int = 5 * 1024**3`(30분 1080p, 휴대폰 16~20Mbps면 3.6~4.5GB에 여유를 둔 값. S3·R2 단일 PUT 상한과 같아 작은 파일 경로도 그대로 된다), `presign_expires_seconds: int = 3600`(다운로드·원본 읽기·작업자 산출물 URL), `upload_presign_expires_seconds: int = 1800`(사용자 업로드 PUT URL만), `job_lease_seconds: int = 1800`, `job_max_attempts: int = 3`, `job_queue_timeout_seconds: int = 7200`, `cors_origin_regex: str = ""`, `expose_docs: bool = False`(개발은 `backend/.env.example`의 `EXPOSE_DOCS=true`와 `scripts/dev.sh`가 켠다), `max_request_bytes: int = 1_048_576`, `max_internal_request_bytes: int = 16_777_216`. `backend/.env.example`에도 같은 키. 비밀값은 `.get_secret_value()`로만 읽는다. `database_url`은 비밀번호가 들어 있어 `repr`에서 뺀다.
  - `cors_origins`(property): `frontend_base_url`을 쉼표로 나누고 끝의 `/`를 뗀 목록. `frontend_base_url`에 `*`가 있으면 설정 오류(프리뷰 출처는 `cors_origin_regex`).
- `core/matrix/grid_sentinel_http_manager.py`: `install_http(app, settings)`가 BC와 무관한 HTTP 처리를 붙인다. 바깥쪽부터 `ServerErrorMiddleware`(Starlette) → `CORSMiddleware` → `BodyLimitMiddleware` → `CatchAllMiddleware` → 라우터.
  - 모든 오류 본문은 `{"error": str, "detail": ...}`이다. 요청 검증 실패는 422 `ValidationError`(detail은 pydantic 오류 목록에서 `input`을 뺀 것), Starlette `HTTPException`(401·404·405·413 등)은 `HTTPError`(detail은 예외의 detail), 처리되지 않은 예외는 500 `InternalError`(detail `"서버 오류"`, `logging.exception`으로 기록). 500도 CORS 안쪽에서 만들어져 허용 출처면 CORS 헤더가 붙는다.
  - 본문 상한: `Content-Length`가 상한을 넘으면 바로 413, 없으면(chunked) 읽으면서 세어 넘는 순간 413. `/api/v1/internal/`로 시작하고 `X-Worker-Token`이 `worker_token`과 맞는(`hmac.compare_digest`) 요청만 `max_internal_request_bytes`, 나머지는 `max_request_bytes`. FastAPI는 인증 의존성보다 본문 파싱을 먼저 하므로, 인증되지 않은 요청이 큰 본문을 끝까지 읽게 하지 않는다.
  - CORS: `allow_origins=cors_origins`, `allow_origin_regex=cors_origin_regex`(빈 값이면 없음), `allow_credentials=False`.
- `main.py`: `create_app(settings)`가 `install_http`, 라우터 등록, `register_error_handlers(app)`을 하고 `app = create_app(get_settings())`. 공개 `GET /health`는 `{status: "ok", worker_last_claimed_at: 시각 | null}`(editing `GetWorkerStatus`, `editing_jobs`의 가장 늦은 `claimed_at`)이고 작업자 id 같은 다른 정보는 내보내지 않는다. `expose_docs=False`면 `docs_url`·`redoc_url`·`openapi_url`을 None으로 둔다.
- `scripts/setup_r2_bucket.py`: R2 버킷 CORS(허용 출처 = `cors_origins`, PUT·GET·HEAD, `Content-Type` 헤더, `ETag` 노출, MaxAge 3600)와 수명주기 규칙(`projects/` 객체는 `--retention-days`(기본 14)일 뒤 삭제, 끝나지 않은 멀티파트 업로드는 1일 뒤 중단)을 넣는다. `--dry-run`은 보낼 JSON만 출력한다. R2 CORS는 정규식을 지원하지 않아 `cors_origin_regex` 출처에서는 브라우저 업로드가 막힌다. 보관 기간이 지나면 DB의 프로젝트는 남지만 원본·산출물이 지워져 썸네일·다운로드 URL이 404가 된다.
- `scripts/delete_user.py <이메일 | user id> [--yes]`: 메일로 받은 회원 삭제 요구(개인정보 보호법 제36조, 10일 안)를 운영자가 손으로 처리한다. 운영 백엔드 컨테이너 안에서 `docker exec -it cutpick-backend-1 python -m scripts.delete_user <이메일>`로 지울 행·R2 `projects/{id}/` 객체 수를 먼저 보고, 같은 명령에 `--yes`를 붙여 지운다. `access_logs.user_id`·`admin_audit_logs.actor_user_id`는 행을 두고 NULL로 끊고, 처리 결과는 `admin_audit_logs`(`action=user_delete`, `target=user:<id>`)에 남는다. 순서와 종료 코드는 스크립트 docstring. 화면 탈퇴(`DELETE /api/v1/auth/me`, 본문 `{"confirm": "탈퇴"}`, 204·쿠키 삭제, 처리 중 작업이 있으면 409 `AccountBusy`)와 장기 미접속 파기(`prune_expired_records`, 마지막 로그인 365일)도 같은 삭제(identity `DeleteAccount`)를 쓴다. BC마다 자기 데이터는 core `grid_smith_erasure_manager.AccountDataEraser` 구현으로 지우고, 목록은 `scripts/account_erasers.py` 한 곳에서 묶는다(결정 2026-12-21). 프로젝트 기록은 만든 지 90일 뒤 같은 정리가 지운다.
- `scripts/export_openapi.py [출력 경로]`: 공개 API의 OpenAPI 문서를 파일로 쓴다(기본 `backend/openapi.json`, git 무시). `EXPOSE_DOCS=false`여도 만든다. 앱이 이 파일로 Dart 클라이언트를 만든다(생성기는 앱 쪽에서 돌린다). Claude 결정(사용자가 병렬 진행 지시, 2026-12-11).
- `requirements.txt`: `boto3`.

### 영상 여행일지·브이로그 (③, 설계 2026-12-18)
자세한 설계는 `docs/design/video-diary.md` 7장. 구현이 머지되면 위 절들에 녹인다. 마이그레이션은 없다.
- `ProjectKind`에 `travel_video`·`vlog`(`DIARY_KINDS`), `INPUT_KINDS = PHOTO_KINDS + DIARY_KINDS`. `JobKind`에 `diary_compose`(planning)·`diary_render`(rendering). `FailureCode` `clips_too_long`(재시도 불가).
- `POST "/diary"` `{style: "travel"|"vlog", prompt 0~500, items 3~20(클립 1개 이상), show_place, blur=true}` → `CreatedPhotoProjectResponse`. 크기 상한은 사진 15MB, 클립 2 GiB(`max_clip_bytes`), 합계 4 GiB(`max_diary_total_bytes`). travel은 메모 1자 이상.
- `POST "/{project_id}/input-upload-urls"` `{names 1~20}` → `{uploads:[{name, upload_url, upload_headers}]}`. awaiting_upload인 INPUT_KINDS 프로젝트 소유자만.
- diary_compose 완료: 구성표 검사(item ≤ 입력 수, item 비감소, 장면 1.5~8초, 합계 15~60초)와 `diary/meta.json`·`clean/scenes/1..S.mp4` head 확인, 어기거나 없으면 422. 숏폼 `diary-1`을 만들고 diary_render를 큐에 넣는다. diary_render는 `duration`을 받는다.
- 훅 제목 고치기는 diary면 diary_render, 자막 스타일 고치기는 diary면 409.

## 5. 테스트

- `tests/pure/editing/`: 엔티티 상태 머신 전체, 값 객체 검증, EDL 형식, 유스케이스(가짜 저장소·저장소·시계는 `fakes.py`), `docs/spec/*.schema.json`과 pydantic 모델의 키·경계값 일치(`test_contracts.py`).
- `tests/integration/editing/`: 저장소(Postgres, SKIP LOCKED로 두 세션이 같은 작업을 받지 않음), API 전체 흐름(speech·silent), 재시도·업로드 URL 재발급, 나눠 올리기(`test_multipart_upload_api.py`, R2 어댑터는 `test_r2_multipart.py`가 Stubber로), 저장소 장애 503, 작업자 토큰, 실제 `get_session`으로 저장 후 재조회 1건.
- `tests/integration/test_http.py`: 오류 본문 형식, 500 + CORS 헤더, 본문 상한(Content-Length·chunked, 내부 경로), CORS preflight. `tests/integration/test_main.py`: 문서 끄기, OpenAPI에서 내부 API 숨김과 enum.
- `tests/pure/core/test_settings.py`(출처 목록, 비밀값), `tests/pure/test_setup_r2_bucket.py`(버킷 설정값, 네트워크 없음).
- 마이그레이션: `backend/alembic/versions/`에 autogenerate로 만들고 `command.check`가 통과해야 한다.

## 6. 로컬 실행

모두 `backend/`에서 실행한다.

1. DB: `docker compose up -d`. `backend/docker-compose.yml`이 postgres:16(사용자 `app`, 비밀번호 `change-me`, `127.0.0.1:5432`에만 연다)을 띄우고 `backend/docker/initdb/01-create-test-db.sql`이 처음 한 번 `app_test`를 만들고, `backend/docker/initdb/02-create-readonly-role.sql`이 Postgres MCP용 조회 전용 역할 `app_readonly`(비밀번호 `readonly`)를 만든다. 이미 있는 볼륨에는 `backend/scripts/apply_readonly_role.sh`로 역할을 적용한다.
2. 설정: `backend/.env.example`을 `backend/.env`로 복사해 값을 채운다.
3. 마이그레이션: `.venv/bin/alembic upgrade head`
4. 서버: `.venv/bin/uvicorn main:app --reload`
5. 테스트: `.venv/bin/python -m pytest -q`(테스트 DB `app_test`를 쓴다)
6. R2 버킷: `.venv/bin/python -m scripts.setup_r2_bucket --dry-run`으로 확인한 뒤 `--dry-run` 없이 실행한다.
