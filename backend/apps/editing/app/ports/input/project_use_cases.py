"""프로젝트 유스케이스 입력 포트."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.editing.app.dtos.post import PostDto
from apps.editing.app.dtos.project_dtos import (
    ConfirmTranscriptCommand,
    CreatedPhotoProjectDto,
    CreatedProjectDto,
    CreateDiaryProjectCommand,
    CreatePhotoProjectCommand,
    CreateTravelProjectCommand,
    CreateProjectCommand,
    EditHookTitleCommand,
    EditPostCommand,
    EditSubtitleStyleCommand,
    InputUploadUrlsDto,
    IssueInputUploadUrlsCommand,
    MergePersonsCommand,
    ProjectDto,
    ProjectPageDto,
    SelectProtagonistCommand,
    SetTrainingConsentCommand,
    SplitPersonCommand,
    ShortDto,
    TranscriptSegmentDto,
)


class CreateProject(ABC):
    @abstractmethod
    def execute(self, cmd: CreateProjectCommand) -> CreatedProjectDto: ...


class CreatePhotoProject(ABC):
    @abstractmethod
    def execute(self, cmd: CreatePhotoProjectCommand) -> CreatedPhotoProjectDto: ...


class CreateTravelProject(ABC):
    @abstractmethod
    def execute(self, cmd: CreateTravelProjectCommand) -> CreatedPhotoProjectDto: ...


class CreateDiaryProject(ABC):
    @abstractmethod
    def execute(self, cmd: CreateDiaryProjectCommand) -> CreatedPhotoProjectDto: ...


class IssueInputUploadUrls(ABC):
    @abstractmethod
    def execute(self, cmd: IssueInputUploadUrlsCommand) -> InputUploadUrlsDto: ...


class CompleteUpload(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto: ...


class GetProject(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto: ...


class ListProjects(ABC):
    @abstractmethod
    def execute(self, owner_id: UUID, *, limit: int, offset: int) -> ProjectPageDto: ...


class MergePersons(ABC):
    @abstractmethod
    def execute(self, cmd: MergePersonsCommand) -> ProjectDto: ...


class SplitPerson(ABC):
    @abstractmethod
    def execute(self, cmd: SplitPersonCommand) -> ProjectDto: ...


class ResetPersons(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto: ...


class SelectProtagonist(ABC):
    @abstractmethod
    def execute(self, cmd: SelectProtagonistCommand) -> ProjectDto: ...


class GetTranscript(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> list[TranscriptSegmentDto]: ...


class ConfirmTranscript(ABC):
    @abstractmethod
    def execute(self, cmd: ConfirmTranscriptCommand) -> ProjectDto: ...


class ListShorts(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> list[ShortDto]: ...


class RetryProject(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> ProjectDto: ...


class IssueUploadUrl(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, owner_id: UUID) -> CreatedProjectDto: ...


class EditHookTitle(ABC):
    @abstractmethod
    def execute(self, cmd: EditHookTitleCommand) -> ProjectDto: ...


class EditPost(ABC):
    @abstractmethod
    def execute(self, cmd: EditPostCommand) -> PostDto: ...


class EditSubtitleStyle(ABC):
    @abstractmethod
    def execute(self, cmd: EditSubtitleStyleCommand) -> ProjectDto: ...


class SetTrainingConsent(ABC):
    @abstractmethod
    def execute(self, cmd: SetTrainingConsentCommand) -> ProjectDto: ...
