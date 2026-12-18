"""고객 목록·상세를 SQL로 읽는다. 사용자 한 명에 프로젝트·세션 집계를 붙인다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.readers._tables import PHOTO_KINDS, projects, sessions, users
from apps.admin.app.dtos.customer_dtos import CustomerProject, CustomerRecord, CustomerStats
from apps.admin.app.ports.output.customer_reader import CustomerReader
from apps.admin.domain.value_objects.customer_cursor import CustomerCursor

_done = projects.c.status == "done"
_project_stats = (
    select(
        projects.c.owner_id,
        func.count().label("projects"),
        func.count().filter(projects.c.kind == "video").label("video_projects"),
        func.count().filter(projects.c.kind.in_(PHOTO_KINDS)).label("photo_projects"),
        func.count().filter(_done).label("done"),
        func.count().filter(projects.c.status == "failed").label("failed"),
        func.sum(func.jsonb_array_length(projects.c.shorts)).filter(_done).label("shorts"),
        func.sum(projects.c.size_bytes).label("uploaded_bytes"),
        func.max(projects.c.updated_at).label("last_project_at"),
    )
    .group_by(projects.c.owner_id)
    .subquery("p")
)
_STATS = ("projects", "video_projects", "photo_projects", "done", "failed", "shorts", "uploaded_bytes")


def _query(now: datetime) -> Select:
    live = (
        select(sessions.c.user_id, func.count().label("live_sessions"))
        .where(sessions.c.expires_at > now)
        .group_by(sessions.c.user_id)
        .subquery("s")
    )
    p = _project_stats
    return (
        select(
            users.c.id, users.c.nickname, users.c.email, users.c.provider, users.c.created_at, users.c.last_login_at,
            func.coalesce(p.c.last_project_at, users.c.last_login_at).label("last_active_at"),
            *(func.coalesce(p.c[name], 0).label(name) for name in _STATS),
            func.coalesce(live.c.live_sessions, 0).label("live_sessions"),
        )
        .select_from(users.outerjoin(p, p.c.owner_id == users.c.id).outerjoin(live, live.c.user_id == users.c.id))
    )


def _record(row) -> CustomerRecord:
    m = row._mapping
    stats = CustomerStats(**{name: int(m[name]) for name in (*_STATS, "live_sessions")})
    return CustomerRecord(
        id=m["id"], nickname=m["nickname"], email=m["email"], provider=m["provider"], created_at=m["created_at"],
        last_login_at=m["last_login_at"], last_active_at=m["last_active_at"], stats=stats,
    )


class SqlCustomerReader(CustomerReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def page(self, after: CustomerCursor | None, limit: int, now: datetime) -> list[CustomerRecord]:
        q = _query(now).subquery("c")
        stmt = select(q).order_by(q.c.last_active_at.desc(), q.c.id.desc()).limit(limit)
        if after is not None:
            stmt = stmt.where(tuple_(q.c.last_active_at, q.c.id) < tuple_(after.last_active_at, after.user_id))
        return [_record(r) for r in self._session.execute(stmt)]

    def get(self, user_id: UUID, now: datetime) -> CustomerRecord | None:
        row = self._session.execute(_query(now).where(users.c.id == user_id)).first()
        return _record(row) if row else None

    def projects(self, user_id: UUID) -> list[CustomerProject]:
        rows = self._session.execute(
            select(projects.c.id, projects.c.kind, projects.c.status, projects.c.failed_stage, projects.c.created_at)
            .where(projects.c.owner_id == user_id)
            .order_by(projects.c.created_at.desc())
        )
        return [CustomerProject(**r._mapping) for r in rows]
