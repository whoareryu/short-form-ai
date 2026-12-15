"""identity_users를 테이블 이름으로 읽는다(읽기 전용, identity BC를 import하지 않는다).

관리 BC만의 예외다(docs/ARCHITECTURE.md 4절). 열 이름이 바뀌면 통합 테스트가 깨진다.
"""

from uuid import UUID

from sqlalchemy import String, Uuid, column, select, table
from sqlalchemy.orm import Session

from apps.admin.app.ports.output.user_reader import UserReader

_users = table("identity_users", column("id", Uuid), column("nickname", String))


class SqlUserReader(UserReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def nickname(self, user_id: UUID) -> str | None:
        return self._session.scalar(select(_users.c.nickname).where(_users.c.id == user_id))
