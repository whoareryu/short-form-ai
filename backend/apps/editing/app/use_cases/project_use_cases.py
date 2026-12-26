"""프로젝트 유스케이스 구현."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from apps.editing.app.dtos.post import PostDto
from apps.editing.app.dtos.project_dtos import (
    ConfirmTranscriptCommand,
    CutDto,
    CreatedPhotoProjectDto,
    CreatedProjectDto,
    CreateDiaryProjectCommand,
    CreatePhotoProjectCommand,
    CreateProjectCommand,
    CreateTravelProjectCommand,
    EditHookTitleCommand,
    EditPostCommand,
    EditSubtitleStyleCommand,
    InputUploadUrlsDto,
    IssueInputUploadUrlsCommand,
    MergePersonsCommand,
    PersonDto,
    PersonMemberDto,
    PhotoUploadDto,
    ProjectDto,
    ProjectPageDto,
    ProjectSummaryDto,
    PromptNoteDto,
    SelectProtagonistCommand,
    SetTrainingConsentCommand,
    ShortDto,
    SplitPersonCommand,
    TrackDto,
    TranscriptSegmentDto,
)
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.input.project_use_cases import (
    CompleteUpload,
    ConfirmTranscript,
    CreateDiaryProject,
    CreatePhotoProject,
    CreateProject,
    CreateTravelProject,
    EditHookTitle,
    EditPost,
    EditSubtitleStyle,
    GetProject,
    GetTranscript,
    IssueInputUploadUrls,
    IssueUploadUrl,
    ListProjects,
    ListShorts,
    MergePersons,
    ResetPersons,
    RetryProject,
    SelectProtagonist,
    SetTrainingConsent,
    SplitPerson,
)
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.app.ports.output.short_feedback_repository import ShortFeedbackRepository
from apps.editing.app.use_cases._shared import (
    compose_payload,
    diary_compose_payload,
    diary_render_payload,
    enqueue_job,
    ensure_can_create_project,
    ensure_can_start_work,
    load_project,
    media_kind_of,
    plan_payload,
    promo_render_payload,
    protagonist_payload,
    reap_stale_jobs_for_project,
    render_payload,
    to_feedback_dto,
    transcript_payload,
)
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import InvalidStateTransition, InvalidValue, JobNotFound
from apps.editing.domain.value_objects.end_card import EndCard
from apps.editing.domain.value_objects.person import Person
from apps.editing.domain.value_objects.photo import Photo
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import (
    DIARY_KINDS,
    INPUT_KINDS,
    PHOTO_KINDS,
    JobKind,
    ProjectKind,
    ProjectStatus,
)


def _to_project_dto(project: Project, storage: ObjectStorage, settings: EditingSettings) -> ProjectDto:
    def url(name: str) -> str:
        return storage.presign_get(project.artifact_key(name), expires_seconds=settings.presign_expires_seconds)

    def member(m: Person) -> PersonMemberDto:
        tracks = [TrackDto(track_id=t.track_id, thumbnail_url=url(t.thumbnail_name) if t.thumbnail_name else None)
                  for t in project.tracks_of(m.person_id)]
        return PersonMemberDto(person_id=m.person_id, thumbnail_url=url(project.thumbnail_of(m.person_id)),
                               tracks=tracks, split_from=m.split_from)

    persons = [
        PersonDto(person_id=p.person_id, thumbnail_url=url(project.thumbnail_of(p.person_id)),
                  members=[member(m) for m in project.members_of(p.person_id)])
        for p in project.visible_persons
    ]
    source_url = None
    # 업로드 전에는 원본이 없다. 사진 프로젝트는 원본 영상이 없다
    if project.kind == ProjectKind.VIDEO and project.status != ProjectStatus.AWAITING_UPLOAD:
        source_url = storage.presign_get(project.source_key, expires_seconds=settings.presign_expires_seconds)
    return ProjectDto(
        id=project.id,
        kind=project.kind.value,
        prompt=project.prompt,
        prompt_note=(PromptNoteDto(status=project.prompt_note.status.value, note=project.prompt_note.note)
                     if project.prompt_note else None),
        show_place=project.show_place,
        filename=project.filename,
        content_type=project.content_type,
        size_bytes=project.size_bytes,
        status=project.status.value,
        media_kind=project.media_kind.value if project.media_kind else None,
        persons=persons,
        protagonist_person_ids=list(project.protagonist_person_ids),
        blur_enabled=project.blur_enabled,
        reframe_enabled=project.reframe_enabled,
        failure_code=project.failure_code.value if project.failure_code else None,
        failed_stage=project.failed_stage.value if project.failed_stage else None,
        failure_reason=project.failure_reason,
        retries_left=project.retries_left(settings.max_project_retries),
        rerender_failed_at=project.rerender_failed_at,
        source_url=source_url,
        training_consent=project.training_consent,
        training_consent_at=project.training_consent_at,
        training_consent_withdrawn_at=project.training_consent_withdrawn_at,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def _to_created_dto(project: Project, storage: ObjectStorage, settings: EditingSettings) -> CreatedProjectDto:
    """업로드 presigned PUT URL을 붙인다."""
    upload_url = storage.presign_put(
        project.source_key,
        content_type=project.content_type,
        content_length=project.size_bytes,
        expires_seconds=settings.upload_presign_expires_seconds,
    )
    return CreatedProjectDto(
        project=_to_project_dto(project, storage, settings),
        upload_url=upload_url,
        upload_headers={"Content-Type": project.content_type},
    )


class CreateProjectService(CreateProject):
    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: CreateProjectCommand) -> CreatedProjectDto:
        now = self._clock.now()
        self._projects.lock_owner(cmd.owner_id)
        ensure_can_create_project(self._projects, cmd.owner_id, now, self._settings)
        project = Project.create(
            project_id=uuid4(),
            owner_id=cmd.owner_id,
            filename=cmd.filename,
            content_type=cmd.content_type,
            size_bytes=cmd.size_bytes,
            max_size_bytes=self._settings.max_upload_bytes,
            now=now,
            training_consent=cmd.training_consent,
            prompt=cmd.prompt,
        )
        self._projects.add(project)
        return _to_created_dto(project, self._storage, self._settings)


class CreatePhotoProjectService(CreatePhotoProject):
    """사진 프로젝트를 만들고 사진마다 presigned PUT URL을 붙인다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: CreatePhotoProjectCommand) -> CreatedPhotoProjectDto:
        now = self._clock.now()
        self._projects.lock_owner(cmd.owner_id)
        ensure_can_create_project(self._projects, cmd.owner_id, now, self._settings)
        project = Project.create_photo(
            project_id=uuid4(),
            owner_id=cmd.owner_id,
            prompt=cmd.prompt,
            photos=[(p.filename, p.content_type, p.size_bytes) for p in cmd.photos],
            max_photo_bytes=self._settings.max_photo_bytes,
            now=now,
        )
        self._projects.add(project)
        return _to_created_photo_dto(project, self._storage, self._settings)


class CreateTravelProjectService(CreateTravelProject):
    """여행일지(사진 3~20장 + 메모) 프로젝트를 만들고 사진마다 presigned PUT URL을 붙인다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: CreateTravelProjectCommand) -> CreatedPhotoProjectDto:
        now = self._clock.now()
        self._projects.lock_owner(cmd.owner_id)
        ensure_can_create_project(self._projects, cmd.owner_id, now, self._settings)
        project = Project.create_travel(
            project_id=uuid4(),
            owner_id=cmd.owner_id,
            prompt=cmd.prompt,
            photos=[(p.filename, p.content_type, p.size_bytes) for p in cmd.photos],
            max_photo_bytes=self._settings.max_photo_bytes,
            now=now,
            show_place=cmd.show_place,
            blur_enabled=cmd.blur_enabled,
        )
        self._projects.add(project)
        return _to_created_photo_dto(project, self._storage, self._settings)


class CreateDiaryProjectService(CreateDiaryProject):
    """여행일지 영상·브이로그(사진·클립 3~20개, 클립 1개 이상) 프로젝트를 만들고 입력마다 presigned PUT URL을 붙인다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: CreateDiaryProjectCommand) -> CreatedPhotoProjectDto:
        now = self._clock.now()
        self._projects.lock_owner(cmd.owner_id)
        ensure_can_create_project(self._projects, cmd.owner_id, now, self._settings)
        project = Project.create_diary(
            project_id=uuid4(),
            owner_id=cmd.owner_id,
            style=cmd.style,
            prompt=cmd.prompt,
            items=[(p.filename, p.content_type, p.size_bytes) for p in cmd.items],
            max_photo_bytes=self._settings.max_photo_bytes,
            max_clip_bytes=self._settings.max_clip_bytes,
            max_total_bytes=self._settings.max_diary_total_bytes,
            now=now,
            show_place=cmd.show_place,
            blur_enabled=cmd.blur_enabled,
        )
        self._projects.add(project)
        return _to_created_photo_dto(project, self._storage, self._settings)


def _input_upload(project: Project, photo: Photo, storage: ObjectStorage, settings: EditingSettings) -> PhotoUploadDto:
    return PhotoUploadDto(
        name=photo.name,
        upload_url=storage.presign_put(
            project.artifact_key(photo.name),
            content_type=photo.content_type,
            content_length=photo.size_bytes,
            expires_seconds=settings.upload_presign_expires_seconds,
        ),
        upload_headers={"Content-Type": photo.content_type},
    )


def _to_created_photo_dto(project: Project, storage: ObjectStorage, settings: EditingSettings) -> CreatedPhotoProjectDto:
    """입력(사진·클립)마다 presigned PUT URL을 붙인다."""
    uploads = [_input_upload(project, p, storage, settings) for p in project.photos]
    return CreatedPhotoProjectDto(project=_to_project_dto(project, storage, settings), uploads=uploads)


class IssueInputUploadUrlsService(IssueInputUploadUrls):
    """업로드 전인 사진·여행일지·브이로그 프로젝트의 입력 일부에 새 presigned PUT URL을 발급한다(URL 만료, 실패한 입력만 다시 올리기)."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._settings = settings

    def execute(self, cmd: IssueInputUploadUrlsCommand) -> InputUploadUrlsDto:
        project = load_project(self._projects, cmd.project_id, owner_id=cmd.owner_id)
        if project.kind not in INPUT_KINDS:
            raise InvalidStateTransition("영상 프로젝트는 upload-url로 원본 업로드 URL을 받는다")
        if project.status != ProjectStatus.AWAITING_UPLOAD:
            raise InvalidStateTransition(f"업로드 대기 상태가 아니다({project.status})")
        if len(set(cmd.names)) != len(cmd.names):
            raise InvalidValue("같은 입력 이름이 여러 번 있다")
        inputs = {p.name: p for p in project.photos}
        unknown = [n for n in cmd.names if n not in inputs]
        if unknown:
            raise InvalidValue(f"없는 입력 이름: {unknown}")
        return InputUploadUrlsDto(uploads=[_input_upload(project, inputs[n], self._storage, self._settings)
                                           for n in cmd.names])


class CompleteUploadService(CompleteUpload):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto:
        self._projects.lock_owner(owner_id)
        project = load_project(self._projects, project_id, for_update=True, owner_id=owner_id)
        if project.status != ProjectStatus.AWAITING_UPLOAD:
            return _to_project_dto(project, self._storage, self._settings)  # 재전송은 멱등 처리
        ensure_can_start_work(self._projects, owner_id, self._settings)
        now = self._clock.now()
        if project.kind in INPUT_KINDS:
            sizes = [self._storage.head(project.artifact_key(p.name)) for p in project.photos]
            project.mark_photos_uploaded(sizes, now)
            project.start_composing(now)
            self._projects.save(project)
            if project.kind in DIARY_KINDS:
                enqueue_job(self._jobs, project, JobKind.DIARY_COMPOSE, diary_compose_payload(project), self._clock,
                            self._settings)
            else:
                enqueue_job(self._jobs, project, JobKind.COMPOSE, compose_payload(project), self._clock, self._settings)
            return _to_project_dto(project, self._storage, self._settings)
        actual_size = self._storage.head(project.source_key)
        project.mark_uploaded(actual_size, now)
        project.start_preprocessing(now)
        self._projects.save(project)
        enqueue_job(self._jobs, project, JobKind.PREPROCESS, {}, self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class ListProjectsService(ListProjects):
    """만료 작업 정리는 하지 않는다(상세 조회 GetProject가 한다)."""

    def __init__(self, projects: ProjectRepository) -> None:
        self._projects = projects

    def execute(self, owner_id: UUID, *, limit: int, offset: int) -> ProjectPageDto:
        found = self._projects.list_by_owner(owner_id, limit=limit + 1, offset=offset)  # 하나 더 읽어 다음 쪽을 안다
        items = [
            ProjectSummaryDto(
                id=p.id, kind=p.kind.value, filename=p.filename, status=p.status.value,
                failure_code=p.failure_code.value if p.failure_code else None,
                shorts_count=sum(1 for s in p.shorts if s.output_name),
                created_at=p.created_at, updated_at=p.updated_at,
            )
            for p in found[:limit]
        ]
        return ProjectPageDto(items=items, next_offset=offset + limit if len(found) > limit else None)


class GetProjectService(GetProject):
    """조회하면서 만료되고 시도가 소진된 작업과 대기 기한을 넘긴 작업을 정리한다(작업자가 모두 꺼져 있어도 실패가 드러나게)."""

    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto:
        load_project(self._projects, project_id, owner_id=owner_id)  # 남의 프로젝트면 정리하기 전에 404
        reap_stale_jobs_for_project(self._projects, self._jobs, project_id, self._clock.now(), self._settings)
        return _to_project_dto(load_project(self._projects, project_id), self._storage, self._settings)


class MergePersonsService(MergePersons):
    """인물 선택 단계에서 인물을 합친다. 작업을 만들지 않아 진행 중 한도를 보지 않는다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: MergePersonsCommand) -> ProjectDto:
        project = load_project(self._projects, cmd.project_id, for_update=True, owner_id=cmd.owner_id)
        if project.merge_persons(cmd.person_ids, self._clock.now()):
            self._projects.save(project)
        return _to_project_dto(project, self._storage, self._settings)


class SplitPersonService(SplitPerson):
    """인물 선택 단계에서 한 인물의 트랙 일부를 떼어 새 인물로 만든다. 작업을 만들지 않아 진행 중 한도를 보지 않는다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: SplitPersonCommand) -> ProjectDto:
        project = load_project(self._projects, cmd.project_id, for_update=True, owner_id=cmd.owner_id)
        if project.split_person(cmd.track_ids, self._clock.now()):
            self._projects.save(project)
        return _to_project_dto(project, self._storage, self._settings)


class ResetPersonsService(ResetPersons):
    """합치고 나눈 인물을 전처리가 묶은 그대로 되돌린다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto:
        project = load_project(self._projects, project_id, for_update=True, owner_id=owner_id)
        if project.reset_persons(self._clock.now()):
            self._projects.save(project)
        return _to_project_dto(project, self._storage, self._settings)


class SetTrainingConsentService(SetTrainingConsent):
    """AI 개선 동의를 켜거나 끈다. 작업을 만들지 않아 한도를 보지 않는다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, clock: Clock,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: SetTrainingConsentCommand) -> ProjectDto:
        project = load_project(self._projects, cmd.project_id, for_update=True, owner_id=cmd.owner_id)
        if project.set_training_consent(cmd.consent, self._clock.now()):
            self._projects.save(project)
        return _to_project_dto(project, self._storage, self._settings)


class SelectProtagonistService(SelectProtagonist):
    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: SelectProtagonistCommand) -> ProjectDto:
        self._projects.lock_owner(cmd.owner_id)
        project = load_project(self._projects, cmd.project_id, for_update=True, owner_id=cmd.owner_id)
        if project.status == ProjectStatus.AWAITING_PROTAGONIST:  # 같은 선택의 재전송은 한도와 상관없다
            ensure_can_start_work(self._projects, cmd.owner_id, self._settings)
        if not project.select_protagonist(cmd.person_ids, cmd.blur_enabled, self._clock.now(),
                                          cmd.reframe_enabled):
            return _to_project_dto(project, self._storage, self._settings)  # 같은 선택의 재전송
        self._projects.save(project)
        payload = {
            "media_kind": media_kind_of(project).value,
            **protagonist_payload(project),
            "blur_enabled": project.blur_enabled,
        }
        enqueue_job(self._jobs, project, JobKind.ANALYZE, payload, self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class GetTranscriptService(GetTranscript):
    def __init__(self, projects: ProjectRepository) -> None:
        self._projects = projects

    def execute(self, project_id: UUID, owner_id: UUID) -> list[TranscriptSegmentDto]:
        project = load_project(self._projects, project_id, owner_id=owner_id)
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
        self._projects.lock_owner(cmd.owner_id)
        project = load_project(self._projects, cmd.project_id, for_update=True, owner_id=cmd.owner_id)
        if project.status == ProjectStatus.AWAITING_TRANSCRIPT_REVIEW:
            ensure_can_start_work(self._projects, cmd.owner_id, self._settings)
        edits = {e.segment_id: e.text for e in cmd.edits}
        if len(edits) != len(cmd.edits):
            raise InvalidValue("같은 segment_id를 여러 번 고칠 수 없다")
        end_card = EndCard.of(cmd.end_card.channel_name, cmd.end_card.video_url) if cmd.end_card else None
        project.confirm_transcript(edits, self._clock.now(), end_card)
        self._projects.save(project)
        enqueue_job(self._jobs, project, JobKind.PLAN, plan_payload(project), self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class ListShortsService(ListShorts):
    def __init__(self, projects: ProjectRepository, feedbacks: ShortFeedbackRepository, storage: ObjectStorage,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._feedbacks = feedbacks
        self._storage = storage
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> list[ShortDto]:
        project = load_project(self._projects, project_id, owner_id=owner_id)
        feedbacks = {f.short_id: f for f in self._feedbacks.list_for_project(project.id)}
        return [
            ShortDto(
                short_id=s.short_id,
                index=s.index,
                title=s.title,
                style=s.style.value,
                start=s.start,
                end=s.end,
                hook_title=s.edl.get("hook_title"),
                cuts=[CutDto(start=c["start"], end=c["end"]) for c in s.edl.get("cuts", [])],
                download_url=self._storage.presign_get(
                    project.artifact_key(s.output_name), expires_seconds=self._settings.presign_expires_seconds,
                    download_filename=f"short-{s.index + 1}.mp4",
                )
                if s.output_name
                else None,
                feedback=to_feedback_dto(feedbacks[s.short_id]) if s.short_id in feedbacks else None,
                post=PostDto.of(s.post) if s.post else None,
            )
            for s in project.shorts
        ]


class EditHookTitleService(EditHookTitle):
    """숏폼 하나의 훅 제목을 고치고 그 숏폼만 다시 렌더한다."""

    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: EditHookTitleCommand) -> ProjectDto:
        return _rerender_short(self._projects, self._jobs, self._storage, self._clock, self._settings,
                               cmd.project_id, cmd.owner_id, lambda project, now: project.edit_hook_title(cmd.short_id, cmd.hook_title, now))


class EditPostService(EditPost):
    """숏폼 하나의 글을 통째로 바꾼다. 영상은 다시 만들지 않는다."""

    def __init__(self, projects: ProjectRepository, clock: Clock) -> None:
        self._projects = projects
        self._clock = clock

    def execute(self, cmd: EditPostCommand) -> PostDto:
        project = load_project(self._projects, cmd.project_id, for_update=True, owner_id=cmd.owner_id)
        post = cmd.post.to_post()
        project.edit_post(cmd.short_id, post, self._clock.now())
        self._projects.save(project)
        return PostDto.of(post)


class EditSubtitleStyleService(EditSubtitleStyle):
    """숏폼 하나의 자막 스타일을 바꾸고 그 숏폼만 다시 렌더한다(영상 프로젝트만)."""

    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, cmd: EditSubtitleStyleCommand) -> ProjectDto:
        return _rerender_short(self._projects, self._jobs, self._storage, self._clock, self._settings,
                               cmd.project_id, cmd.owner_id, lambda project, now: project.edit_subtitle_style(cmd.short_id, cmd.style, now))


def _rerender_short(projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage, clock: Clock,
                    settings: EditingSettings, project_id: UUID, owner_id: UUID,
                    edit: Callable[[Project, datetime], Short | None]) -> ProjectDto:
    """완성된 숏폼 하나를 고쳐(edit) 그 숏폼만 다시 렌더한다. edit가 None이면(같은 값) 작업을 만들지 않는다."""
    projects.lock_owner(owner_id)
    project = load_project(projects, project_id, for_update=True, owner_id=owner_id)
    if project.status == ProjectStatus.DONE:  # done은 세지 않는다. 다시 만들면 rendering이 된다
        ensure_can_start_work(projects, owner_id, settings)
    edited = edit(project, clock.now())
    if edited is None:
        return _to_project_dto(project, storage, settings)  # 같은 값
    projects.save(project)
    # 고친 값은 payload에만 담는다. 렌더가 성공하면 complete가 프로젝트에 반영한다
    if project.kind in DIARY_KINDS:
        enqueue_job(jobs, project, JobKind.DIARY_RENDER, diary_render_payload(project, edited), clock, settings)
    elif project.kind in PHOTO_KINDS:
        enqueue_job(jobs, project, JobKind.PROMO_RENDER, promo_render_payload(project, edited), clock, settings)
    else:
        enqueue_job(jobs, project, JobKind.RENDER, render_payload(project, (edited,)), clock, settings)
    return _to_project_dto(project, storage, settings)


class RetryProjectService(RetryProject):
    """실패한 단계를 마지막 작업과 같은 payload로 다시 큐에 넣는다."""

    def __init__(self, projects: ProjectRepository, jobs: JobRepository, storage: ObjectStorage,
                 clock: Clock, settings: EditingSettings) -> None:
        self._projects = projects
        self._jobs = jobs
        self._storage = storage
        self._clock = clock
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto:
        self._projects.lock_owner(owner_id)
        project = load_project(self._projects, project_id, for_update=True, owner_id=owner_id)
        if project.status == ProjectStatus.FAILED and project.retries_left(self._settings.max_project_retries) > 0:
            ensure_can_start_work(self._projects, owner_id, self._settings)  # 다시 시도할 수 없으면 그 오류가 먼저다
        stage = project.retry(self._clock.now(), self._settings.max_project_retries)
        self._projects.save(project)
        last = self._jobs.latest_for_project(project.id, stage)
        if last is None:
            raise JobNotFound(f"다시 시도할 이전 작업이 없다({stage})")
        enqueue_job(self._jobs, project, stage, last.payload, self._clock, self._settings)
        return _to_project_dto(project, self._storage, self._settings)


class IssueUploadUrlService(IssueUploadUrl):
    """업로드 전인 프로젝트에 새 presigned PUT URL을 발급한다."""

    def __init__(self, projects: ProjectRepository, storage: ObjectStorage, settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> CreatedProjectDto:
        project = load_project(self._projects, project_id, owner_id=owner_id)
        if project.kind in INPUT_KINDS:
            raise InvalidStateTransition("사진·여행일지·브이로그 프로젝트는 input-upload-urls로 입력마다 URL을 받는다")
        if project.status != ProjectStatus.AWAITING_UPLOAD:
            raise InvalidStateTransition(f"업로드 대기 상태가 아니다({project.status})")
        return _to_created_dto(project, self._storage, self._settings)
