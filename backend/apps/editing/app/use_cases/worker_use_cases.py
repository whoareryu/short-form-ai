"""작업자 유스케이스 구현."""

from apps.editing.app.dtos.job_dtos import (
    ArtifactUrlsCommand,
    ArtifactUrlsDto,
    ClaimedJobDto,
    ClaimJobCommand,
    CompleteJobCommand,
    FailJobCommand,
    JobLeaseDto,
    JobWorkerCommand,
)
from apps.editing.app.dtos.job_results import (
    AnalyzeResult,
    PlanResult,
    PreprocessResult,
    RenderResult,
    parse_job_result,
)
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.input.worker_use_cases import (
    ClaimJob,
    CompleteJob,
    FailJob,
    HeartbeatJob,
    IssueArtifactUrls,
)
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.app.use_cases.project_use_cases import enqueue_job, load_project, plan_payload
from apps.editing.domain.entities.job import LEASE_EXPIRED, Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import InvalidArtifactName, InvalidJobResult, InvalidValue, JobNotFound
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import JobKind, MediaKind, ProjectStatus
from apps.editing.domain.value_objects.transcript import TranscriptSegment


def _load_job(jobs: JobRepository, job_id, *, for_update: bool = False) -> Job:
    job = jobs.get(job_id, for_update=for_update)
    if job is None:
        raise JobNotFound(f"작업 없음: {job_id}")
    return job


def _fail_project(projects: ProjectRepository, job: Job, error: str, now) -> None:
    project = load_project(projects, job.project_id, for_update=True)
    if project.status in (ProjectStatus.DONE, ProjectStatus.FAILED):
        return  # 이미 끝난 프로젝트는 그대로 둔다(작업 정리가 막히지 않게)
    project.fail(f"{job.kind} 작업 실패: {error}", now)
    projects.save(project)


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
            expired.expire(now)
            self._jobs.save(expired)
            _fail_project(self._projects, expired, LEASE_EXPIRED, now)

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
            lease_expires_at=job.lease_expires_at,
        )


class HeartbeatJobService(HeartbeatJob):
    def __init__(self, jobs: JobRepository, clock: Clock, settings: EditingSettings) -> None:
        self._jobs = jobs
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: JobWorkerCommand) -> JobLeaseDto:
        job = _load_job(self._jobs, cmd.job_id, for_update=True)
        job.heartbeat(cmd.worker_id, self._clock.now(), self._settings.job_lease_seconds)
        self._jobs.save(job)
        return JobLeaseDto(job_id=job.id, lease_expires_at=job.lease_expires_at)


class CompleteJobService(CompleteJob):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: CompleteJobCommand) -> None:
        now = self._clock.now()
        job = _load_job(self._jobs, cmd.job_id, for_update=True)
        job.ensure_owned_by(cmd.worker_id, now)
        result = parse_job_result(job.kind, cmd.result)
        project = load_project(self._projects, job.project_id, for_update=True)
        try:
            self._record(job.kind, result, project, now)
        except (InvalidValue, InvalidArtifactName) as e:
            raise InvalidJobResult(f"{job.kind} 결과를 반영할 수 없다: {e}") from e
        self._projects.save(project)
        job.succeed(cmd.worker_id, now)
        self._jobs.save(job)

    def _record(self, kind: JobKind, result, project: Project, now) -> None:
        """결과를 Project에 반영하고 3장 표에 따라 다음 작업을 만든다."""
        if kind == JobKind.PREPROCESS:
            assert isinstance(result, PreprocessResult)
            persons = [Person(p.person_id, p.thumbnail_name) for p in result.persons]
            project.record_preprocessing(MediaKind(result.media_kind), persons, now)
        elif kind == JobKind.ANALYZE:
            assert isinstance(result, AnalyzeResult)
            segments = [TranscriptSegment(s.segment_id, s.start, s.end, s.text) for s in result.transcript]
            project.record_analysis(segments, now)
            if project.status == ProjectStatus.PLANNING:
                self._enqueue(project, JobKind.PLAN, plan_payload(project))
        elif kind == JobKind.PLAN:
            assert isinstance(result, PlanResult)
            shorts = [Short(s.short_id, i, s.title, s.style, s.start, s.end, s.edl)
                      for i, s in enumerate(result.shorts)]
            project.record_plan(shorts, now)
            self._enqueue(project, JobKind.RENDER, {
                "protagonist_person_id": project.protagonist_person_id,
                "blur_enabled": project.blur_enabled,
                "shorts": [
                    {"short_id": s.short_id, "index": s.index, "title": s.title, "style": s.style.value,
                     "start": s.start, "end": s.end, "edl": dict(s.edl)}
                    for s in project.shorts
                ],
            })
        else:
            assert isinstance(result, RenderResult)
            outputs = {o.short_id: o.output_name for o in result.outputs}
            if len(outputs) != len(result.outputs):
                raise InvalidValue("short_id가 중복된다")
            project.record_render(outputs, now)

    def _enqueue(self, project: Project, kind: JobKind, payload: dict) -> None:
        enqueue_job(self._jobs, project, kind, payload, self._clock, self._settings)


class FailJobService(FailJob):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, clock: Clock) -> None:
        self._projects = projects
        self._jobs = jobs
        self._clock = clock

    def execute(self, cmd: FailJobCommand) -> None:
        now = self._clock.now()
        job = _load_job(self._jobs, cmd.job_id, for_update=True)
        retried = job.fail(cmd.worker_id, cmd.error, cmd.retryable, now)
        self._jobs.save(job)
        if not retried:
            _fail_project(self._projects, job, cmd.error, now)


class IssueArtifactUrlsService(IssueArtifactUrls):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: ArtifactUrlsCommand) -> ArtifactUrlsDto:
        job = _load_job(self._jobs, cmd.job_id)
        job.ensure_owned_by(cmd.worker_id, self._clock.now())
        project = load_project(self._projects, job.project_id)
        expires = self._settings.presign_expires_seconds
        return ArtifactUrlsDto(
            put={n: self._storage.presign_put(project.artifact_key(n), content_type=None, content_length=None,
                                             expires_seconds=expires)
                 for n in cmd.put},
            get={n: self._storage.presign_get(project.artifact_key(n), expires_seconds=expires)
                 for n in cmd.get},
        )
