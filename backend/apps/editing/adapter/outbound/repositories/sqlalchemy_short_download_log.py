"""숏폼 다운로드 기록 구현."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortDownloadOrm
from apps.editing.app.ports.output.short_download_log import ShortDownloadLog


class SqlAlchemyShortDownloadLog(ShortDownloadLog):
    """commit하지 않는다. 한 줄 upsert로 센다(동시에 눌러도 빠지지 않는다)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, project_id: UUID, short_id: str, now: datetime) -> None:
        stmt = insert(ShortDownloadOrm).values(project_id=project_id, short_id=short_id, count=1,
                                               first_at=now, last_at=now)
        self._session.execute(stmt.on_conflict_do_update(
            index_elements=["project_id", "short_id"],
            set_={"count": ShortDownloadOrm.count + 1, "last_at": stmt.excluded.last_at},
        ))
