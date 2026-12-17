"""나눠 올리기(멀티파트 업로드) 유스케이스 구현. 큰 원본 영상만 쓴다. 작은 파일은 presigned PUT 한 번으로 올린다."""

from uuid import UUID

from apps.editing.app.dtos.multipart_upload_dtos import (
    CompleteMultipartUploadCommand,
    MultipartUploadDto,
    PartUploadDto,
)
from apps.editing.app.dtos.project_dtos import ProjectDto
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.input.multipart_upload_use_cases import (
    AbortMultipartUpload,
    CompleteMultipartUpload,
    SignUploadParts,
    StartMultipartUpload,
)
from apps.editing.app.ports.input.project_use_cases import CompleteUpload
from apps.editing.app.ports.output.multipart_upload_storage import MultipartUploadStorage
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.app.use_cases._shared import load_project
from apps.editing.domain.entities.project import Project
from apps.editing.domain.errors import InvalidStateTransition, InvalidUpload
from apps.editing.domain.value_objects.statuses import ProjectKind, ProjectStatus
from apps.editing.domain.value_objects.upload_parts import UploadPart, plan_upload_parts


def _require_video(project: Project) -> None:
    if project.kind != ProjectKind.VIDEO:
        raise InvalidStateTransition("사진 프로젝트는 나눠 올리지 않는다")


def _require_awaiting_upload(project: Project) -> None:
    _require_video(project)
    if project.status != ProjectStatus.AWAITING_UPLOAD:
        raise InvalidStateTransition(f"업로드 대기 상태가 아니다({project.status})")


def _plan(project: Project, settings: EditingSettings) -> tuple[UploadPart, ...]:
    return plan_upload_parts(project.size_bytes, settings.upload_part_bytes)


def _sign(storage: MultipartUploadStorage, project: Project, upload_id: str, parts: list[UploadPart],
          settings: EditingSettings) -> list[PartUploadDto]:
    return [
        PartUploadDto(
            part_number=p.number,
            size=p.size,
            upload_url=storage.presign_upload_part(
                project.source_key, upload_id, p.number, content_length=p.size,
                expires_seconds=settings.upload_presign_expires_seconds,
            ),
        )
        for p in parts
    ]


class StartMultipartUploadService(StartMultipartUpload):
    """업로드를 시작하고 파트마다 presigned PUT URL을 준다."""

    def __init__(self, projects: ProjectRepository, storage: MultipartUploadStorage,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID) -> MultipartUploadDto:
        project = load_project(self._projects, project_id, owner_id=owner_id)
        _require_awaiting_upload(project)
        parts = _plan(project, self._settings)
        upload_id = self._storage.start_multipart(project.source_key, content_type=project.content_type)
        return MultipartUploadDto(
            upload_id=upload_id,
            part_size=parts[0].size,
            parts=_sign(self._storage, project, upload_id, list(parts), self._settings),
        )


class SignUploadPartsService(SignUploadParts):
    """고른 파트의 URL을 다시 준다. 느린 회선에서 URL이 만료됐거나 파트를 다시 올릴 때 쓴다."""

    def __init__(self, projects: ProjectRepository, storage: MultipartUploadStorage,
                 settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._settings = settings

    def execute(self, project_id: UUID, owner_id: UUID, upload_id: str,
                part_numbers: list[int]) -> list[PartUploadDto]:
        project = load_project(self._projects, project_id, owner_id=owner_id)
        _require_awaiting_upload(project)
        plan = _plan(project, self._settings)
        if not all(1 <= n <= len(plan) for n in part_numbers):
            raise InvalidUpload(f"파트 번호는 1~{len(plan)}이어야 한다")
        return _sign(self._storage, project, upload_id, [plan[n - 1] for n in part_numbers], self._settings)


class CompleteMultipartUploadService(CompleteMultipartUpload):
    """저장소에서 파트를 합친 뒤 업로드 완료(크기 검증, 전처리 작업 생성)로 이어 간다."""

    def __init__(self, projects: ProjectRepository, storage: MultipartUploadStorage,
                 complete_upload: CompleteUpload, settings: EditingSettings) -> None:
        self._projects = projects
        self._storage = storage
        self._complete_upload = complete_upload
        self._settings = settings

    def execute(self, cmd: CompleteMultipartUploadCommand) -> ProjectDto:
        project = load_project(self._projects, cmd.project_id, owner_id=cmd.owner_id)
        _require_video(project)
        if project.status == ProjectStatus.AWAITING_UPLOAD:
            expected = [p.number for p in _plan(project, self._settings)]
            if [p.part_number for p in cmd.parts] != expected:
                raise InvalidUpload(f"파트 1~{len(expected)}을 순서대로 모두 보내야 한다")
            # 이미 합쳤으면(한도 오류 뒤 다시 부름) 저장소는 아무것도 하지 않고, 업로드 완료가 크기를 확인한다
            self._storage.complete_multipart(project.source_key, cmd.upload_id,
                                             [(p.part_number, p.etag) for p in cmd.parts])
        return self._complete_upload.execute(cmd.project_id, cmd.owner_id)  # 업로드 대기가 지났으면 현재 상태


class AbortMultipartUploadService(AbortMultipartUpload):
    def __init__(self, projects: ProjectRepository, storage: MultipartUploadStorage) -> None:
        self._projects = projects
        self._storage = storage

    def execute(self, project_id: UUID, owner_id: UUID, upload_id: str) -> None:
        project = load_project(self._projects, project_id, owner_id=owner_id)
        _require_video(project)
        self._storage.abort_multipart(project.source_key, upload_id)
