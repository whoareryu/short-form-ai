"""editing BC 조립."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from apps.editing.adapter.outbound.clock.system_clock import SystemClock
from apps.editing.adapter.outbound.repositories.sqlalchemy_job_repository import SqlAlchemyJobRepository
from apps.editing.adapter.outbound.repositories.sqlalchemy_project_repository import (
    SqlAlchemyProjectRepository,
)
from apps.editing.adapter.outbound.repositories.sqlalchemy_short_download_log import SqlAlchemyShortDownloadLog
from apps.editing.adapter.outbound.repositories.sqlalchemy_short_feedback_repository import (
    SqlAlchemyShortFeedbackRepository,
)
from apps.editing.adapter.outbound.storage.r2_object_storage import (
    R2ObjectStorage,
    UnconfiguredObjectStorage,
    create_r2_client,
)
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.input.feedback_use_cases import (
    DeleteShortFeedback,
    RecordShortDownload,
    SubmitShortFeedback,
)
from apps.editing.app.ports.input.project_use_cases import (
    CompleteUpload,
    ConfirmTranscript,
    CreatePhotoProject,
    CreateProject,
    EditHookTitle,
    EditSubtitleStyle,
    GetProject,
    GetTranscript,
    IssueUploadUrl,
    ListProjects,
    ListShorts,
    MergePersons,
    ResetPersons,
    RetryProject,
    SelectProtagonist,
    SetTrainingConsent,
)
from apps.editing.app.ports.input.worker_use_cases import (
    ClaimJob,
    CompleteJob,
    FailJob,
    GetWorkerStatus,
    HeartbeatJob,
    IssueArtifactUrls,
)
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.app.use_cases.feedback_use_cases import (
    DeleteShortFeedbackService,
    RecordShortDownloadService,
    SubmitShortFeedbackService,
)
from apps.editing.app.use_cases.project_use_cases import (
    CompleteUploadService,
    ConfirmTranscriptService,
    CreatePhotoProjectService,
    CreateProjectService,
    EditHookTitleService,
    EditSubtitleStyleService,
    GetProjectService,
    GetTranscriptService,
    IssueUploadUrlService,
    ListProjectsService,
    ListShortsService,
    MergePersonsService,
    ResetPersonsService,
    RetryProjectService,
    SelectProtagonistService,
    SetTrainingConsentService,
)
from apps.editing.app.use_cases.worker_use_cases import (
    ClaimJobService,
    CompleteJobService,
    FailJobService,
    GetWorkerStatusService,
    HeartbeatJobService,
    IssueArtifactUrlsService,
)
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import SessionDep
from core.matrix.grid_zion_session_manager import CurrentUserIdDep  # noqa: F401  inbound가 쓰도록 다시 내보낸다


def get_editing_settings() -> EditingSettings:
    s = get_settings()
    return EditingSettings(
        max_upload_bytes=s.max_upload_bytes,
        presign_expires_seconds=s.presign_expires_seconds,
        upload_presign_expires_seconds=s.upload_presign_expires_seconds,
        job_lease_seconds=s.job_lease_seconds,
        job_max_attempts=s.job_max_attempts,
        job_queue_timeout_seconds=s.job_queue_timeout_seconds,
        worker_alive_seconds=s.worker_alive_seconds,
        retry_backoff_seconds=s.retry_backoff_seconds,
        max_shorts=s.max_shorts,
        max_short_seconds=s.max_short_seconds,
        max_active_projects_per_user=s.max_active_projects_per_user,
        max_daily_projects_per_user=s.max_daily_projects_per_user,
        max_active_projects_total=s.max_active_projects_total,
    )


@lru_cache(maxsize=1)
def get_object_storage() -> ObjectStorage:
    s = get_settings()
    if not s.r2_endpoint_url or not s.r2_bucket:
        return UnconfiguredObjectStorage()
    client = create_r2_client(s.r2_endpoint_url, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
    return R2ObjectStorage(client, s.r2_bucket)


def get_clock() -> Clock:
    return SystemClock()


def get_worker_token() -> str:
    """작업자가 보내야 하는 토큰(설정값). 검사는 inbound의 `require_worker_token`이 한다."""
    return get_settings().worker_token.get_secret_value()


SettingsDep = Annotated[EditingSettings, Depends(get_editing_settings)]
StorageDep = Annotated[ObjectStorage, Depends(get_object_storage)]
ClockDep = Annotated[Clock, Depends(get_clock)]


def get_create_project(session: SessionDep, storage: StorageDep, clock: ClockDep,
                       settings: SettingsDep) -> CreateProject:
    return CreateProjectService(SqlAlchemyProjectRepository(session), storage, clock, settings)


def get_create_photo_project(session: SessionDep, storage: StorageDep, clock: ClockDep,
                             settings: SettingsDep) -> CreatePhotoProject:
    return CreatePhotoProjectService(SqlAlchemyProjectRepository(session), storage, clock, settings)


def get_complete_upload(session: SessionDep, storage: StorageDep, clock: ClockDep,
                        settings: SettingsDep) -> CompleteUpload:
    return CompleteUploadService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                 storage, clock, settings)


def get_list_projects(session: SessionDep) -> ListProjects:
    return ListProjectsService(SqlAlchemyProjectRepository(session))


def get_get_project(session: SessionDep, storage: StorageDep, clock: ClockDep,
                    settings: SettingsDep) -> GetProject:
    return GetProjectService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                             storage, clock, settings)


def get_merge_persons(session: SessionDep, storage: StorageDep, clock: ClockDep,
                      settings: SettingsDep) -> MergePersons:
    return MergePersonsService(SqlAlchemyProjectRepository(session), storage, clock, settings)


def get_set_training_consent(session: SessionDep, storage: StorageDep, clock: ClockDep,
                             settings: SettingsDep) -> SetTrainingConsent:
    return SetTrainingConsentService(SqlAlchemyProjectRepository(session), storage, clock, settings)


def get_reset_persons(session: SessionDep, storage: StorageDep, clock: ClockDep,
                      settings: SettingsDep) -> ResetPersons:
    return ResetPersonsService(SqlAlchemyProjectRepository(session), storage, clock, settings)


def get_select_protagonist(session: SessionDep, storage: StorageDep, clock: ClockDep,
                           settings: SettingsDep) -> SelectProtagonist:
    return SelectProtagonistService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                    storage, clock, settings)


def get_get_transcript(session: SessionDep) -> GetTranscript:
    return GetTranscriptService(SqlAlchemyProjectRepository(session))


def get_confirm_transcript(session: SessionDep, storage: StorageDep, clock: ClockDep,
                           settings: SettingsDep) -> ConfirmTranscript:
    return ConfirmTranscriptService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                    storage, clock, settings)


def get_list_shorts(session: SessionDep, storage: StorageDep, settings: SettingsDep) -> ListShorts:
    return ListShortsService(SqlAlchemyProjectRepository(session), SqlAlchemyShortFeedbackRepository(session),
                             storage, settings)


def get_submit_short_feedback(session: SessionDep, clock: ClockDep) -> SubmitShortFeedback:
    return SubmitShortFeedbackService(SqlAlchemyProjectRepository(session), SqlAlchemyShortFeedbackRepository(session),
                                      clock)


def get_delete_short_feedback(session: SessionDep) -> DeleteShortFeedback:
    return DeleteShortFeedbackService(SqlAlchemyProjectRepository(session), SqlAlchemyShortFeedbackRepository(session))


def get_record_short_download(session: SessionDep, clock: ClockDep) -> RecordShortDownload:
    return RecordShortDownloadService(SqlAlchemyProjectRepository(session), SqlAlchemyShortDownloadLog(session), clock)


def get_retry_project(session: SessionDep, storage: StorageDep, clock: ClockDep,
                      settings: SettingsDep) -> RetryProject:
    return RetryProjectService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                               storage, clock, settings)


def get_edit_hook_title(session: SessionDep, storage: StorageDep, clock: ClockDep,
                        settings: SettingsDep) -> EditHookTitle:
    return EditHookTitleService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                storage, clock, settings)


def get_edit_subtitle_style(session: SessionDep, storage: StorageDep, clock: ClockDep,
                            settings: SettingsDep) -> EditSubtitleStyle:
    return EditSubtitleStyleService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                    storage, clock, settings)


def get_issue_upload_url(session: SessionDep, storage: StorageDep, settings: SettingsDep) -> IssueUploadUrl:
    return IssueUploadUrlService(SqlAlchemyProjectRepository(session), storage, settings)


def get_claim_job(session: SessionDep, storage: StorageDep, clock: ClockDep,
                  settings: SettingsDep) -> ClaimJob:
    return ClaimJobService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                           storage, clock, settings)


def get_heartbeat_job(session: SessionDep, storage: StorageDep, clock: ClockDep,
                      settings: SettingsDep) -> HeartbeatJob:
    return HeartbeatJobService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                               storage, clock, settings)


def get_complete_job(session: SessionDep, storage: StorageDep, clock: ClockDep,
                     settings: SettingsDep) -> CompleteJob:
    return CompleteJobService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                              storage, clock, settings)


def get_fail_job(session: SessionDep, clock: ClockDep, settings: SettingsDep) -> FailJob:
    return FailJobService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session), clock, settings)


def get_issue_artifact_urls(session: SessionDep, storage: StorageDep,
                            settings: SettingsDep) -> IssueArtifactUrls:
    return IssueArtifactUrlsService(SqlAlchemyProjectRepository(session), SqlAlchemyJobRepository(session),
                                    storage, settings)


def get_worker_status(session: SessionDep) -> GetWorkerStatus:
    return GetWorkerStatusService(SqlAlchemyJobRepository(session))
