"""숏폼 평가 저장소 포트."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.editing.domain.entities.short_feedback import ShortFeedback


class ShortFeedbackRepository(ABC):
    @abstractmethod
    def get(self, project_id: UUID, short_id: str) -> ShortFeedback | None: ...

    @abstractmethod
    def save(self, feedback: ShortFeedback) -> None:
        """(project_id, short_id)마다 하나. 있으면 덮어쓴다."""

    @abstractmethod
    def delete(self, project_id: UUID, short_id: str) -> None:
        """없으면 아무것도 하지 않는다."""

    @abstractmethod
    def list_for_project(self, project_id: UUID) -> list[ShortFeedback]: ...
