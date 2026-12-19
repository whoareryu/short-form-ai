"""작업자 유스케이스 구현."""

from datetime import datetime

from apps.editing.app.dtos.job_dtos import (
    ArtifactUrlsCommand,
    ArtifactUrlsDto,
    ClaimedJobDto,
    ClaimJobCommand,
    CompleteJobCommand,
    FailJobCommand,
    JobLeaseDto,
    JobWorkerCommand,
    WorkerStatusDto,
)
from apps.editing.app.dtos.job_results import (
    AnalyzeResult,
    ComposeResult,
    DiaryComposeResult,
    JobResult,
    PlanResult,
    PreprocessResult,
    RenderResult,
    TravelComposeResult,
    parse_job_result,
)
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.dtos.storyboard import TRAVEL_MAX_TOTAL_SECONDS, validate_diary_storyboard, validate_storyboard
from apps.editing.app.ports.input.worker_use_cases import (
    ClaimJob,
    CompleteJob,
    FailJob,
    HeartbeatJob,
    IssueArtifactUrls,
    GetWorkerStatus,
)
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.app.use_cases._shared import (
    clean_photo_names,
    clean_scene_names,
    diary_render_payload,
    enqueue_job,
    fail_project,
    load_project,
    plan_payload,
    promo_render_payload,
    reap_expired_job,
    reap_queue_timed_out_job,
    render_payload,
    worker_alive,
)
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import (
    InvalidArtifactName,
    InvalidJobResult,
    InvalidStateTransition,
    InvalidValue,
    JobNotFound,
    StorageUnavailable,
)
from apps.editing.domain.value_objects.person import Person, PersonTrack
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import (
    FailureCode,
    JobKind,
    MediaKind,
    ProjectKind,
    ProjectStatus,
    SubtitleStyle,
)
from apps.editing.domain.value_objects.transcript import TranscriptSegment


def _load_job(jobs: JobRepository, job_id, *, for_update: bool = False) -> Job:
    job = jobs.get(job_id, for_update=for_update)
    if job is None:
        raise JobNotFound(f"작업 없음: {job_id}")
    return job


def _lease_of(job: Job) -> datetime:
    """claim·heartbeat 직후라 리스가 있다. 없으면 상태가 꼬인 것이다."""
    if job.lease_expires_at is None:
        raise InvalidStateTransition(f"리스가 없는 작업이다: {job.id}")
    return job.lease_expires_at


class ClaimJobService(ClaimJob):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: ClaimJobCommand) -> ClaimedJobDto | None:
        try:
            kinds = None if cmd.kinds is None else [JobKind(k) for k in cmd.kinds]
        except ValueError as e:
            raise InvalidValue(f"알 수 없는 작업 종류: {cmd.kinds}") from e
        now = self._clock.now()
        for expired in self._jobs.expired_exhausted(now):
            reap_expired_job(self._projects, self._jobs, expired, now)
        timeout = self._settings.job_queue_timeout_seconds
        if not worker_alive(self._jobs, now, self._settings):  # 살아 있으면 줄이 밀린 것이다
            for stale in self._jobs.queue_timed_out(now, timeout):
                reap_queue_timed_out_job(self._projects, self._jobs, stale, now, timeout)

        job = self._jobs.next_claimable(now, kinds)
        if job is None:
            return None
        job.claim(cmd.worker_id, now, self._settings.job_lease_seconds)
        self._jobs.save(job)
        project = load_project(self._projects, job.project_id)
        return ClaimedJobDto(
            job_id=job.id,
            project_id=job.project_id,
            kind=job.kind.value,
            attempt=job.attempts,
            payload=job.payload,
            source_url=self._storage.presign_get(
                project.source_key, expires_seconds=self._settings.presign_expires_seconds
            ),
            lease_expires_at=_lease_of(job),
        )


class HeartbeatJobService(HeartbeatJob):
    """리스를 연장하고 원본 URL을 새로 발급한다."""

    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: JobWorkerCommand) -> JobLeaseDto:
        job = _load_job(self._jobs, cmd.job_id, for_update=True)
        job.heartbeat(cmd.worker_id, self._clock.now(), self._settings.job_lease_seconds)
        self._jobs.save(job)
        project = load_project(self._projects, job.project_id)
        # 저장소 장애로 URL을 못 받아도 리스 연장은 살린다. 작업자는 이전 URL을 계속 쓴다
        try:
            source_url = self._storage.presign_get(
                project.source_key, expires_seconds=self._settings.presign_expires_seconds
            )
        except StorageUnavailable:
            source_url = None
        return JobLeaseDto(job_id=job.id, lease_expires_at=_lease_of(job), source_url=source_url)


class CompleteJobService(CompleteJob):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings
        # 결과를 Project에 반영하고 3장 표에 따라 다음 작업을 만든다
        self._handlers = {
            JobKind.PREPROCESS: self._record_preprocess,
            JobKind.ANALYZE: self._record_analyze,
            JobKind.PLAN: self._record_plan,
            JobKind.RENDER: self._record_render,
            JobKind.COMPOSE: self._record_compose,
            JobKind.PROMO_RENDER: self._record_promo_render,  # 출력 promo-1 하나, 렌더 결과와 같은 형식
            JobKind.DIARY_COMPOSE: self._record_diary_compose,
            JobKind.DIARY_RENDER: self._record_diary_render,  # 출력 diary-1 하나, 렌더 결과와 같은 형식
        }

    def execute(self, cmd: CompleteJobCommand) -> None:
        now = self._clock.now()
        job = _load_job(self._jobs, cmd.job_id, for_update=True)
        if job.is_succeeded_by(cmd.worker_id):
            return  # 같은 작업자의 재전송은 멱등 처리
        job.ensure_owned_by(cmd.worker_id)
        project = load_project(self._projects, job.project_id, for_update=True)
        try:
            self._handlers[job.kind](project, job, cmd.result, now)
        except (InvalidValue, InvalidArtifactName) as e:
            raise InvalidJobResult(f"{job.kind} 결과를 반영할 수 없다: {e}") from e
        # 선택 키(계약 4장). 위 처리기가 종류별 형식으로 이미 검증했다. 옛 작업자는 보내지 않아 None이다
        cost = parse_job_result(JobResult, {k: v for k, v in cmd.result.items() if k == "llm_cost_usd"}).llm_cost_usd
        self._projects.save(project)
        job.succeed(cmd.worker_id, now, llm_cost_usd=cost)
        self._jobs.save(job)

    def _require_artifacts(self, project: Project, names: list[str]) -> None:
        missing = [n for n in names if self._storage.head(project.artifact_key(n)) is None]
        if missing:
            raise InvalidJobResult(f"저장소에 없는 산출물: {missing}")

    def _record_preprocess(self, project: Project, job: Job, data: dict, now) -> None:
        result = parse_job_result(PreprocessResult, data)
        names = [p.thumbnail_name for p in result.persons]
        names += [t.thumbnail_name for p in result.persons for t in p.tracks or () if t.thumbnail_name is not None]
        self._require_artifacts(project, names)
        persons = [
            Person(p.person_id, p.thumbnail_name,
                   tracks=None if p.tracks is None else tuple(PersonTrack(t.track_id, t.thumbnail_name) for t in p.tracks))
            for p in result.persons
        ]
        project.record_preprocessing(MediaKind(result.media_kind), persons, now)

    def _record_analyze(self, project: Project, job: Job, data: dict, now) -> None:
        result = parse_job_result(AnalyzeResult, data)
        segments = [TranscriptSegment(s.segment_id, s.start, s.end, s.text) for s in result.transcript]
        project.record_analysis(segments, now)
        if project.status == ProjectStatus.PLANNING:
            self._enqueue(project, JobKind.PLAN, plan_payload(project))

    def _record_plan(self, project: Project, job: Job, data: dict, now) -> None:
        result = parse_job_result(PlanResult, data)
        limits = self._settings
        if not 1 <= len(result.shorts) <= limits.max_shorts:
            raise InvalidJobResult(f"숏폼은 1~{limits.max_shorts}개여야 한다: {len(result.shorts)}개")
        # 출력 길이(컷 길이 합)로 잰다. 무음 영상 숏폼은 원본 곳곳의 장면을 이어 붙여 start~end가 길 수 있다
        too_long = [s.short_id for s in result.shorts
                    if sum(c.end - c.start for c in s.edl.cuts) > limits.max_short_seconds]
        if too_long:
            raise InvalidJobResult(f"{limits.max_short_seconds}초를 넘는 숏폼: {too_long}")
        shorts = [Short(s.short_id, i, s.title, s.style, s.start, s.end, s.edl.model_dump(),
                        post=s.post.to_post() if s.post else None)
                  for i, s in enumerate(result.shorts)]
        note = result.prompt_note.to_prompt_note() if result.prompt_note else None
        project.record_plan(shorts, now, prompt_note=note)
        self._enqueue(project, JobKind.RENDER, render_payload(project, project.shorts))

    def _record_compose(self, project: Project, job: Job, data: dict, now) -> None:
        """장면 구성표를 숏폼 promo-1 하나의 edl로 둔다(훅 제목 고치기·결과 목록을 그대로 쓰게).

        여행일지는 흐림을 거친 clean/1..N.jpg가 모두 올라와 있어야 받는다(옛 작업자가 흐림 없이 처리한 결과를 막는다)."""
        if project.kind == ProjectKind.TRAVEL:
            result = parse_job_result(TravelComposeResult, data)
            validate_storyboard(result.storyboard, len(project.photos), TRAVEL_MAX_TOTAL_SECONDS)
            self._require_artifacts(project, clean_photo_names(project))
        else:
            result = parse_job_result(ComposeResult, data)
            validate_storyboard(result.storyboard, len(project.photos))
        sb = result.storyboard
        short = Short("promo-1", 0, sb.hook_title, SubtitleStyle.HIGHLIGHT, 0, sb.duration(), sb.model_dump(),
                      post=result.post.to_post() if result.post else None)
        project.record_plan([short], now)
        self._enqueue(project, JobKind.PROMO_RENDER, promo_render_payload(project))

    def _record_diary_compose(self, project: Project, job: Job, data: dict, now) -> None:
        """구성표를 숏폼 diary-1 하나의 edl로 둔다. 메타 요약(diary/meta.json)과 흐리고 메타를 지운 장면 영상
        clean/scenes/1..S.mp4가 모두 올라와 있어야 받는다(diary_render는 원본이 아니라 이것만 쓴다)."""
        result = parse_job_result(DiaryComposeResult, data)
        sb = result.storyboard
        validate_diary_storyboard(sb, len(project.photos))
        self._require_artifacts(project, ["diary/meta.json", *clean_scene_names(len(sb.scenes))])
        short = Short("diary-1", 0, sb.hook_title, SubtitleStyle.HIGHLIGHT, 0, sb.duration(), sb.model_dump(),
                      post=result.post.to_post() if result.post else None)
        project.record_plan([short], now)
        self._enqueue(project, JobKind.DIARY_RENDER, diary_render_payload(project))

    def _record_diary_render(self, project: Project, job: Job, data: dict, now) -> None:
        [short] = project.shorts
        self._apply_render(project, data, now, {short.short_id: job.payload["storyboard"]}, allow_duration=True)

    def _record_render(self, project: Project, job: Job, data: dict, now) -> None:
        """출력 short_id 집합은 payload shorts의 short_id 집합과 같아야 한다. duration은 홍보 영상만 보낸다."""
        edls = {s["short_id"]: s["edl"] for s in job.payload["shorts"]}
        styles = {s["short_id"]: SubtitleStyle(s["style"]) for s in job.payload["shorts"] if "style" in s}
        self._apply_render(project, data, now, edls, allow_duration=False, styles=styles)

    def _record_promo_render(self, project: Project, job: Job, data: dict, now) -> None:
        [short] = project.shorts
        self._apply_render(project, data, now, {short.short_id: job.payload["storyboard"]}, allow_duration=True)

    def _apply_render(self, project: Project, data: dict, now, edls: dict[str, dict], *, allow_duration: bool,
                      styles: dict[str, SubtitleStyle] | None = None) -> None:
        """edls는 그 작업이 렌더한 숏폼별 edl(payload)이다. 출력 short_id 집합이 이 키와 같아야 하고 결과에 반영한다.
        styles는 그 작업이 렌더한 숏폼별 자막 스타일(payload)이고 함께 반영한다."""
        expected = set(edls)
        result = parse_job_result(RenderResult, data)
        outputs = {o.short_id: o.output_name for o in result.outputs}
        if len(outputs) != len(result.outputs):
            raise InvalidValue("short_id가 중복된다")
        if set(outputs) != expected:
            raise InvalidJobResult(f"출력 short_id가 작업의 숏폼과 다르다: 받은 {sorted(outputs)}, 기대 {sorted(expected)}")
        durations = {o.short_id: o.duration for o in result.outputs if o.duration is not None}
        if durations and not allow_duration:
            raise InvalidJobResult("duration은 promo_render 결과만 보낼 수 있다")
        self._require_artifacts(project, list(outputs.values()))
        project.record_render(outputs, now, durations, edls, styles)

    def _enqueue(self, project: Project, kind: JobKind, payload: dict) -> None:
        enqueue_job(self._jobs, project, kind, payload, self._clock, self._settings)


class FailJobService(FailJob):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: FailJobCommand) -> None:
        """오류 원문은 Job.last_error에만 남기고 Project에는 failure_code만 둔다.

        작업자가 사유(reason)를 알리면 재시도하지 않고 그 사유로 프로젝트를 실패시킨다."""
        now = self._clock.now()
        job = _load_job(self._jobs, cmd.job_id, for_update=True)
        retryable = cmd.retryable and cmd.reason is None
        retried = job.fail(cmd.worker_id, cmd.error, retryable, now,
                           backoff_seconds=self._settings.retry_backoff_seconds)
        self._jobs.save(job)
        if not retried:
            code = FailureCode(cmd.reason) if cmd.reason else FailureCode.JOB_FAILED
            fail_project(self._projects, job, code, now)


class IssueArtifactUrlsService(IssueArtifactUrls):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._settings = settings

    def execute(self, cmd: ArtifactUrlsCommand) -> ArtifactUrlsDto:
        job = _load_job(self._jobs, cmd.job_id)
        job.ensure_owned_by(cmd.worker_id)
        project = load_project(self._projects, job.project_id)
        expires = self._settings.presign_expires_seconds
        return ArtifactUrlsDto(
            put={n: self._storage.presign_put(project.artifact_key(n), content_type=None, content_length=None,
                                             expires_seconds=expires)
                 for n in cmd.put},
            get={n: self._storage.presign_get(project.artifact_key(n), expires_seconds=expires)
                 for n in cmd.get},
        )


class GetWorkerStatusService(GetWorkerStatus):
    """상태 점검용: 작업자가 마지막으로 작업을 받은 시각."""

    def __init__(self, jobs: JobRepository) -> None:
        self._jobs = jobs

    def execute(self) -> WorkerStatusDto:
        return WorkerStatusDto(last_claimed_at=self._jobs.last_claimed_at())
