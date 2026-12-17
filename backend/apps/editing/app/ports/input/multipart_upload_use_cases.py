"""나눠 올리기 유스케이스 인터페이스."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.editing.app.dtos.multipart_upload_dtos import (
    CompleteMultipartUploadCommand,
    MultipartUploadDto,
    PartUploadDto,
)
from apps.editing.app.dtos.project_dtos import ProjectDto


class StartMultipartUpload(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> MultipartUploadDto: ...


class SignUploadParts(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID, upload_id: str,
                part_numbers: list[int]) -> list[PartUploadDto]: ...


class CompleteMultipartUpload(ABC):
    @abstractmethod
    def execute(self, cmd: CompleteMultipartUploadCommand) -> ProjectDto: ...


class AbortMultipartUpload(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID, upload_id: str) -> None: ...
