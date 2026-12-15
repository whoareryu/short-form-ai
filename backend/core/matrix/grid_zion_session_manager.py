"""전역 세션 매니저. 로그인 세션을 쿠키(웹)·Bearer 헤더(앱)와 auth_sessions 테이블로 관리한다.

identity BC가 세션을 만들고 모든 BC가 `CurrentUserIdDep`로 사용자 ID를 읽는다.
클라이언트에는 난수 토큰만 두고, DB에는 그 SHA-256 해시만 저장한다.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, Response
from sqlalchemy import DateTime, String, Uuid, column, delete, select, table
from sqlalchemy.orm import Mapped, Session, mapped_column

from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import Base, SessionDep

SESSION_COOKIE = "cutpick_session"


class Unauthenticated(Exception):
    """로그인 세션이 없거나 만료됐다(401)."""


class AccessRestricted(Exception):
    """허용 목록(ALLOWED_EMAILS)에 없는 사용자다(403). 개발 중 접근 제한."""


# 허용 목록 검사에 이메일만 읽는다. identity BC를 import하지 않으려고 테이블 이름으로 가리킨다
_users = table("identity_users", column("id", Uuid), column("email", String))


class AuthSessionOrm(Base):
    __tablename__ = "auth_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid, index=True)  # identity_users.id (BC 간 FK 없음)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_expires_at(now: datetime) -> datetime:
    return now + timedelta(days=get_settings().session_days)


def create_session(db: Session, user_id: UUID, now: datetime) -> str:
    """새 세션을 만들고 클라이언트에 줄 원본 토큰을 돌려준다. 만료 시각은 `session_expires_at(now)`."""
    token = secrets.token_urlsafe(32)
    db.add(AuthSessionOrm(token_hash=_hash(token), user_id=user_id, created_at=now, expires_at=session_expires_at(now)))
    return token


def user_id_for(db: Session, token: str, now: datetime) -> UUID | None:
    row = db.scalar(select(AuthSessionOrm).where(AuthSessionOrm.token_hash == _hash(token)))
    return row.user_id if row is not None and row.expires_at > now else None


def revoke_session(db: Session, token: str) -> None:
    db.execute(delete(AuthSessionOrm).where(AuthSessionOrm.token_hash == _hash(token)))


def session_token(request: Request) -> str | None:
    """쿠키(웹)를 먼저 보고, 없으면 `Authorization: Bearer <토큰>`(앱)을 본다."""
    if token := request.cookies.get(SESSION_COOKIE):
        return token
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return (token.strip() or None) if scheme.lower() == "bearer" else None


def set_session_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        SESSION_COOKIE, token, max_age=s.session_days * 86400, path="/", domain=s.session_cookie_domain or None,
        secure=s.secure_cookies, httponly=True, samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(
        SESSION_COOKIE, path="/", domain=s.session_cookie_domain or None,
        secure=s.secure_cookies, httponly=True, samesite="lax",
    )


def current_user_id(request: Request, db: SessionDep) -> UUID:
    """쿠키나 Bearer 헤더의 세션으로 로그인한 사용자 ID를 찾는다. 없으면 401, 허용 목록에 없으면 403."""
    token = session_token(request)
    user_id = user_id_for(db, token, datetime.now(UTC)) if token else None
    if user_id is None:
        raise Unauthenticated("로그인이 필요하다")
    allowed = get_settings().allowed_email_set
    if allowed:
        email = db.scalar(select(_users.c.email).where(_users.c.id == user_id))
        if (email or "").strip().lower() not in allowed:
            raise AccessRestricted("지금은 개발 중이라 초대된 사용자만 이용할 수 있어요")
    return user_id


CurrentUserIdDep = Annotated[UUID, Depends(current_user_id)]
