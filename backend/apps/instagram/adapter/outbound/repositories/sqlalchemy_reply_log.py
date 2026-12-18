"""자동 응답 기록 저장소. commit은 부르는 쪽이 한다."""

from datetime import datetime

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from apps.instagram.adapter.outbound.orm_mappers.auto_reply_orm_mapper import to_entity, to_row
from apps.instagram.adapter.outbound.orms.auto_reply_orm import InstagramAutoReplyOrm
from apps.instagram.app.ports.output.reply_log import ReplyLog
from apps.instagram.domain.entities.auto_reply import AutoReply
from apps.instagram.domain.value_objects.reply_kind import ReplyKind, ReplyResult

T = InstagramAutoReplyOrm
# 두 정수 키 advisory lock. 한 정수(bigint) 키를 쓰는 editing의 잠금과 키 공간이 겹치지 않는다
LOCK_NAMESPACE = 0x16AD  # instagram 자동 응답


class SqlAlchemyReplyLog(ReplyLog):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_if_new(self, reply: AutoReply) -> bool:
        """유일 키(source_id)에 걸리면 넣지 않는다. 동시에 온 같은 이벤트도 하나만 들어간다."""
        stmt = insert(T).values(**to_row(reply)).on_conflict_do_nothing(index_elements=["source_id"]).returning(T.id)
        return self._session.execute(stmt).first() is not None

    def lock_sender(self, sender_id: str) -> None:
        """트랜잭션 단위 잠금. 해시가 겹쳐도 서로 기다릴 뿐이다."""
        self._session.execute(select(func.pg_advisory_xact_lock(LOCK_NAMESPACE, func.hashtext(sender_id))))

    def dm_replied_since(self, sender_id: str, since: datetime) -> bool:
        return bool(self._session.scalar(select(exists().where(
            T.kind == ReplyKind.DM.value, T.sender_id == sender_id, T.created_at >= since,
            T.result.in_([ReplyResult.PENDING.value, ReplyResult.SENT.value])))))

    def get(self, source_id: str) -> AutoReply | None:
        orm = self._session.scalars(select(T).where(T.source_id == source_id)).one_or_none()
        return to_entity(orm) if orm else None

    def update(self, reply: AutoReply) -> None:
        self._session.execute(update(T).where(T.source_id == reply.source_id).values(result=reply.result.value))
