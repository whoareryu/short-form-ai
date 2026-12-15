"""Project 저장소 구현."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.orm_mappers import project_orm_mapper as mapper
from apps.editing.adapter.outbound.orms.project_orm import ProjectOrm
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.domain.entities.project import Project
from apps.editing.domain.value_objects.statuses import WORKING_STATUSES


class SqlAlchemyProjectRepository(ProjectRepository):
    """commit하지 않는다. 트랜잭션은 세션 주인이 맡는다."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, project: Project) -> None:
        self._session.add(mapper.to_orm(project))
        self._session.flush()

    def get(self, project_id: UUID, *, for_update: bool = False) -> Project | None:
        stmt = select(ProjectOrm).where(ProjectOrm.id == project_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        row = self._session.scalars(stmt).one_or_none()
        return mapper.to_entity(row) if row else None

    def lock_owner(self, owner_id: UUID) -> None:
        # 트랜잭션 단위 advisory lock. 키는 사용자 id 앞 8바이트(겹쳐도 서로 기다릴 뿐이다)
        key = int.from_bytes(owner_id.bytes[:8], "big", signed=True)
        self._session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    def count_active(self) -> int:
        stmt = select(func.count()).select_from(ProjectOrm).where(
            ProjectOrm.status.in_([s.value for s in WORKING_STATUSES]))
        return self._session.scalar(stmt) or 0

    def count_active_by_owner(self, owner_id: UUID) -> int:
        stmt = select(func.count()).select_from(ProjectOrm).where(
            ProjectOrm.owner_id == owner_id, ProjectOrm.status.in_([s.value for s in WORKING_STATUSES]))
        return self._session.scalar(stmt) or 0

    def count_created_by_owner_since(self, owner_id: UUID, since: datetime) -> int:
        stmt = select(func.count()).select_from(ProjectOrm).where(
            ProjectOrm.owner_id == owner_id, ProjectOrm.created_at >= since)
        return self._session.scalar(stmt) or 0

    def list_by_owner(self, owner_id: UUID, *, limit: int, offset: int) -> list[Project]:
        stmt = (select(ProjectOrm).where(ProjectOrm.owner_id == owner_id)
                .order_by(ProjectOrm.created_at.desc(), ProjectOrm.id.desc()).limit(limit).offset(offset))
        return [mapper.to_entity(row) for row in self._session.scalars(stmt)]

    def save(self, project: Project) -> None:
        # merge는 같은 기본 키의 기존 행(identity map)에 값을 덮어쓴다
        self._session.merge(mapper.to_orm(project))
        self._session.flush()
