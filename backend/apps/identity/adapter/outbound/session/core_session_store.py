"""세션 포트를 core 세션 매니저로 구현한다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from apps.identity.app.dtos.auth_dtos import SessionDto
from apps.identity.app.ports.output.session_store import SessionStore
from core.matrix.grid_zion_session_manager import create_session, revoke_session, session_expires_at


class CoreSessionStore(SessionStore):
    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, user_id: UUID, now: datetime) -> SessionDto:
        return SessionDto(token=create_session(self._session, user_id, now), expires_at=session_expires_at(now))

    def revoke(self, token: str) -> None:
        revoke_session(self._session, token)
