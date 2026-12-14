"""Project 저장소 포트."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from apps.editing.domain.entities.project import Project


class ProjectRepository(ABC):
    @abstractmethod
    def add(self, project: Project) -> None: ...

    @abstractmethod
    def get(self, project_id: UUID, *, for_update: bool = False) -> Project | None: ...

    @abstractmethod
    def save(self, project: Project) -> None: ...

    @abstractmethod
    def count_active_by_owner(self, owner_id: UUID) -> int:
        """소유자의 진행 중(done·failed가 아닌) 프로젝트 수."""

    @abstractmethod
    def count_created_by_owner_since(self, owner_id: UUID, since: datetime) -> int:
        """소유자가 since 이후(같은 시각 포함)에 만든 프로젝트 수."""

    @abstractmethod
    def list_by_owner(self, owner_id: UUID, *, limit: int, offset: int) -> list[Project]:
        """소유자의 프로젝트를 최근 만든 순(created_at, id 내림차순)으로."""
