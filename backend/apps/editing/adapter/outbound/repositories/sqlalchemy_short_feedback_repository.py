"""숏폼 평가 저장소 구현."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.orm_mappers import short_feedback_orm_mapper as mapper
from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortFeedbackOrm
from apps.editing.app.ports.output.short_feedback_repository import ShortFeedbackRepository
from apps.editing.domain.entities.short_feedback import ShortFeedback


class SqlAlchemyShortFeedbackRepository(ShortFeedbackRepository):
    """commit하지 않는다. 저장은 upsert라 같은 숏폼을 동시에 처음 평가해도 하나만 남는다."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _select(self):
        # upsert는 identity map을 거치지 않으므로 읽을 때 행 값으로 다시 채운다
        return select(ShortFeedbackOrm).execution_options(populate_existing=True)

    def get(self, project_id: UUID, short_id: str) -> ShortFeedback | None:
        row = self._session.scalars(self._select().where(
            ShortFeedbackOrm.project_id == project_id, ShortFeedbackOrm.short_id == short_id)).one_or_none()
        return mapper.to_entity(row) if row else None

    def save(self, feedback: ShortFeedback) -> None:
        values = mapper.to_values(feedback)
        stmt = insert(ShortFeedbackOrm).values(values)
        updated = {k: stmt.excluded[k] for k in values if k not in ("project_id", "short_id", "created_at")}
        self._session.execute(stmt.on_conflict_do_update(index_elements=["project_id", "short_id"], set_=updated))

    def delete(self, project_id: UUID, short_id: str) -> None:
        self._session.execute(delete(ShortFeedbackOrm).where(
            ShortFeedbackOrm.project_id == project_id, ShortFeedbackOrm.short_id == short_id))

    def list_for_project(self, project_id: UUID) -> list[ShortFeedback]:
        rows = self._session.scalars(self._select().where(ShortFeedbackOrm.project_id == project_id))
        return [mapper.to_entity(r) for r in rows]
