"""사용자 저장소 SQLAlchemy 구현. commit하지 않는다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.identity.adapter.outbound.orm_mappers.user_orm_mapper import to_entity, to_orm
from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from apps.identity.app.ports.output.user_repository import UserRepository
from apps.identity.domain.entities.user import User
from apps.identity.domain.errors import NicknameTaken, UserAlreadyExists
from apps.identity.domain.value_objects.provider import Provider


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user_id: UUID) -> User | None:
        row = self._session.get(UserOrm, user_id)
        return to_entity(row) if row is not None else None

    def get_by_subject(self, provider: Provider, subject: str) -> User | None:
        row = self._session.scalar(
            select(UserOrm).where(UserOrm.provider == provider.value, UserOrm.provider_subject == subject)
        )
        return to_entity(row) if row is not None else None

    def add(self, user: User) -> None:
        try:
            with self._session.begin_nested():  # 동시 첫 로그인의 유일 제약 위반만 되돌린다
                self._session.add(to_orm(user))
                self._session.flush()
        except IntegrityError as e:
            raise UserAlreadyExists("같은 제공자 계정이 이미 있다") from e

    def save(self, user: User) -> None:
        try:
            with self._session.begin_nested():  # 유일 제약 위반만 되돌리고 요청 트랜잭션은 살린다
                self._session.merge(to_orm(user))
                self._session.flush()
        except IntegrityError as e:
            raise NicknameTaken("이미 쓰는 닉네임이다") from e

    def nickname_taken(self, key: str, except_user_id: UUID) -> bool:
        found = self._session.scalar(
            select(UserOrm.id).where(UserOrm.nickname_key == key, UserOrm.id != except_user_id)
        )
        return found is not None

    def delete(self, user_id: UUID) -> None:
        self._session.execute(delete(UserOrm).where(UserOrm.id == user_id))

    def ids_last_login_before(self, cutoff: datetime) -> list[UUID]:
        return list(self._session.scalars(select(UserOrm.id).where(UserOrm.last_login_at < cutoff)))
