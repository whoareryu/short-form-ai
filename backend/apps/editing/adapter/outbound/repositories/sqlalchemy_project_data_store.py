"""프로젝트와 딸린 행을 지우는 저장소. 평가·다운로드는 프로젝트에 CASCADE지만 지운 수를 알리려고 따로 지운다."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.adapter.outbound.orms.project_orm import ProjectOrm
from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortDownloadOrm, ShortFeedbackOrm
from apps.editing.app.ports.output.project_data_store import ProjectDataStore
from apps.editing.domain.value_objects.statuses import JobStatus

_BUSY = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
# 지우는 순서(딸린 행 먼저). (테이블 이름, ORM, 프로젝트 ID 칸)
_TABLES: list[tuple[str, Any, Any]] = [
    ("editing_short_feedback", ShortFeedbackOrm, ShortFeedbackOrm.project_id),
    ("editing_short_downloads", ShortDownloadOrm, ShortDownloadOrm.project_id),
    ("editing_jobs", JobOrm, JobOrm.project_id),
    ("editing_projects", ProjectOrm, ProjectOrm.id),
]


class SqlAlchemyProjectDataStore(ProjectDataStore):
    def __init__(self, session: Session) -> None:
        self._session = session

    def owned_project_ids(self, owner_id: UUID) -> list[UUID]:
        return list(self._session.scalars(select(ProjectOrm.id).where(ProjectOrm.owner_id == owner_id)))

    def project_ids_created_before(self, cutoff: datetime) -> list[UUID]:
        return list(self._session.scalars(select(ProjectOrm.id).where(ProjectOrm.created_at < cutoff)))

    def busy_project_ids(self, project_ids: list[UUID]) -> set[UUID]:
        if not project_ids:
            return set()
        return set(self._session.scalars(select(JobOrm.project_id).distinct().where(
            JobOrm.project_id.in_(project_ids), JobOrm.status.in_(_BUSY))))

    def count_rows(self, project_ids: list[UUID]) -> dict[str, int]:
        return {name: self._session.scalar(select(func.count()).select_from(orm).where(col.in_(project_ids))) or 0
                for name, orm, col in _TABLES}

    def delete_rows(self, project_ids: list[UUID]) -> dict[str, int]:
        return {name: self._session.execute(delete(orm).where(col.in_(project_ids))).rowcount
                for name, orm, col in _TABLES}
