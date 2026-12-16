"""숏폼 평가·다운로드 기록 유스케이스 입력 포트."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.editing.app.dtos.feedback_dtos import ShortFeedbackDto, SubmitShortFeedbackCommand


class SubmitShortFeedback(ABC):
    @abstractmethod
    def execute(self, cmd: SubmitShortFeedbackCommand) -> ShortFeedbackDto: ...


class DeleteShortFeedback(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, short_id: str, owner_id: UUID) -> None: ...


class RecordShortDownload(ABC):
    @abstractmethod
    def execute(self, project_id: UUID, short_id: str, owner_id: UUID) -> None: ...
