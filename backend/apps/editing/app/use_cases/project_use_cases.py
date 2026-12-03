"""프로젝트 유스케이스 구현."""

from uuid import UUID, uuid4

from apps.editing.app.dtos.project_dtos import (
    ConfirmTranscriptCommand,
    CreatedProjectDto,
    CreateProjectCommand,
    PersonDto,
    ProjectDto,
    SelectProtagonistCommand,
    ShortDto,
    TranscriptSegmentDto,
)
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.input.project_use_cases import (
    CompleteUpload,
    ConfirmTranscript,
    CreateProject,
    GetProject,
    GetTranscript,
    ListShorts,
    SelectProtagonist,
)
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import ProjectNotFound
from apps.editing.domain.value_objects.statuses import JobKind
from apps.editing.domain.value_objects.transcript import TranscriptSegment


def load_project(projects: ProjectRepository, project_id: UUID, *, for_update: bool = False) -> Project:
    project = projects.get(project_id, for_update=for_update)
    if project is None:
        raise ProjectNotFound(f"프로젝트 없음: {project_id}")
    return project


def enqueue_job(jobs: JobRepository, project: Project, kind: JobKind, payload: dict,
                clock: Clock, settings: EditingSettings) -> None:
    jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=kind, payload=payload,
                         max_attempts=settings.job_max_attempts, now=clock.now()))


def transcript_payload(segments: tuple[TranscriptSegment, ...]) -> list[dict]:
    return [{"segment_id": s.segment_id, "start": s.start, "end": s.end, "text": s.text} for s in segments]


def plan_payload(project: Project) -> dict:
    return {"media_kind": project.media_kind.value, "transcript": transcript_payload(project.transcript)}


def _to_project_dto(project: Project, storage: ObjectStorage, settings: EditingSettings) -> ProjectDto:
    persons = [
        PersonDto(
            person_id=p.person_id,
            thumbnail_url=storage.presign_get(
                project.artifact_key(p.thumbnail_name), expires_seconds=settings.presign_expires_seconds
            ),
        )
        for p in project.persons
    ]
    return ProjectDto(
        id=project.id,
        filename=project.filename,
        content_type=project.content_type,
        size_bytes=project.size_bytes,
        status=project.status.value,
        media_kind=project.media_kind.value if project.media_kind else None,
        persons=persons,
        protagonist_person_id=project.protagonist_person_id,
        blur_enabled=project.blur_enabled,
        failure_reason=project.failure_reason,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


class CreateProjectService(CreateProject):
    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: CreateProjectCommand) -> CreatedProjectDto:
        project = Project.create(
            project_id=uuid4(),
            filename=cmd.filename,
            content_type=cmd.content_type,
            size_bytes=cmd.size_bytes,
            max_size_bytes=self._settings.max_upload_bytes,
            now=self._clock.now(),
        )
        self._projects.add(project)
        upload_url = self._storage.presign_put(
            project.source_key,
            content_type=project.content_type,
            content_length=project.size_bytes,
            expires_seconds=self._settings.presign_expires_seconds,
        )
        return CreatedProjectDto(
            project=_to_project_dto(project, self._storage, self._settings),
            upload_url=upload_url,
            upload_headers={"Content-Type": project.content_type},
        )


class CompleteUploadService(CompleteUpload):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, project_id: UUID) -> ProjectDto:
        project = load_project(self._projects, project_id, for_update=True)
        actual_size = self._storage.head(project.source_key)
        now = self._clock.now()
        project.mark_uploaded(actual_size, now)
        project.start_preprocessing(now)
        self._projects.save(project)
        enqueue_job(self._jobs, project, JobKind.PREPROCESS, {}, self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class GetProjectService(GetProject):
    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._settings = settings

    def execute(self, project_id: UUID) -> ProjectDto:
        return _to_project_dto(load_project(self._projects, project_id), self._storage, self._settings)


class SelectProtagonistService(SelectProtagonist):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: SelectProtagonistCommand) -> ProjectDto:
        project = load_project(self._projects, cmd.project_id, for_update=True)
        project.select_protagonist(cmd.person_id, cmd.blur_enabled, self._clock.now())
        self._projects.save(project)
        payload = {
            "media_kind": project.media_kind.value,
            "protagonist_person_id": project.protagonist_person_id,
            "blur_enabled": project.blur_enabled,
        }
        enqueue_job(self._jobs, project, JobKind.ANALYZE, payload, self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class GetTranscriptService(GetTranscript):
    def __init__(self, projects: ProjectRepository) -> None:
        self._projects = projects

    def execute(self, project_id: UUID) -> list[TranscriptSegmentDto]:
        project = load_project(self._projects, project_id)
        return [TranscriptSegmentDto(**item) for item in transcript_payload(project.transcript)]


class ConfirmTranscriptService(ConfirmTranscript):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: ConfirmTranscriptCommand) -> ProjectDto:
        project = load_project(self._projects, cmd.project_id, for_update=True)
        project.confirm_transcript({e.segment_id: e.text for e in cmd.edits}, self._clock.now())
        self._projects.save(project)
        enqueue_job(self._jobs, project, JobKind.PLAN, plan_payload(project), self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class ListShortsService(ListShorts):
    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._settings = settings

    def execute(self, project_id: UUID) -> list[ShortDto]:
        project = load_project(self._projects, project_id)
        return [
            ShortDto(
                short_id=s.short_id,
                index=s.index,
                title=s.title,
                style=s.style.value,
                start=s.start,
                end=s.end,
                download_url=self._storage.presign_get(
                    project.artifact_key(s.output_name), expires_seconds=self._settings.presign_expires_seconds
                )
                if s.output_name
                else None,
            )
            for s in project.shorts
        ]
