"""Project 저장소 포트."""

from abc import ABC, abstractmethod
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
    def list_by_owner(self, owner_id: UUID, *, limit: int, offset: int) -> list[Project]:
        """소유자의 프로젝트를 최근 만든 순(created_at, id 내림차순)으로."""
