"""자동 응답 기록 저장소. commit은 부르는 쪽이 한다."""

from datetime import datetime

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from apps.instagram.adapter.outbound.orm_mappers.auto_reply_orm_mapper import to_entity, to_row
from apps.instagram.adapter.outbound.orms.auto_reply_orm import InstagramAutoReplyOrm
from apps.instagram.app.ports.output.reply_log import ReplyLog
from apps.instagram.domain.entities.auto_reply import AutoReply
from apps.instagram.domain.value_objects.reply_kind import ReplyKind, ReplyResult

T = InstagramAutoReplyOrm


class SqlAlchemyReplyLog(ReplyLog):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_if_new(self, reply: AutoReply) -> bool:
        """유일 키(source_id)에 걸리면 넣지 않는다. 동시에 온 같은 이벤트도 하나만 들어간다."""
        stmt = insert(T).values(**to_row(reply)).on_conflict_do_nothing(index_elements=["source_id"]).returning(T.id)
        return self._session.execute(stmt).first() is not None

    def dm_replied_since(self, sender_id: str, since: datetime) -> bool:
        return bool(self._session.scalar(select(exists().where(
            T.kind == ReplyKind.DM.value, T.sender_id == sender_id, T.created_at >= since,
            T.result.in_([ReplyResult.PENDING.value, ReplyResult.SENT.value])))))

    def get(self, source_id: str) -> AutoReply | None:
        orm = self._session.scalars(select(T).where(T.source_id == source_id)).one_or_none()
        return to_entity(orm) if orm else None

    def update(self, reply: AutoReply) -> None:
        self._session.execute(update(T).where(T.source_id == reply.source_id).values(result=reply.result.value))
