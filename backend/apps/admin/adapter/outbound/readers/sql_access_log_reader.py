"""core의 access_logs를 테이블 이름으로 읽는다(읽기 전용, core ORM을 import하지 않는다).

관리 BC만의 예외다(docs/ARCHITECTURE.md 4절). 열 이름이 바뀌면 통합 테스트가 깨진다.
감지는 필요한 열만 시각순으로 읽어 도메인 규칙이 판정한다(인덱스 (at)).
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, column, desc, func, select, table
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from apps.admin.app.dtos.resource_dtos import IpCount
from apps.admin.app.dtos.visit_dtos import CountryCount, IpRequest, PathCount, ReferrerCount, VisitCounts, VisitDay
from apps.admin.app.ports.output.access_log_reader import AccessLogReader
from apps.admin.app.ports.output.top_ip_reader import TopIpReader
from apps.admin.domain.value_objects.report_range import SERVICE_TZ
from apps.admin.domain.value_objects.security_rules import AccessEvent

_logs = table(
    "access_logs",
    column("at", DateTime(timezone=True)), column("method", String), column("path", String), column("route", String),
    column("status", Integer), column("ip_hash", String), column("ip_prefix", String), column("country", String),
    column("ua", String), column("event", String), column("detail", JSONB), column("referrer_host", String),
    column("source", String),
)
UNKNOWN_COUNTRY = "??"


class SqlAccessLogReader(AccessLogReader, TopIpReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def visit_counts(self, since: datetime, paths: int, referrers: int) -> VisitCounts:
        c = _logs.c
        beacon = c.source == "beacon"
        day = func.date(func.timezone(SERVICE_TZ.key, c.at))
        days = self._session.execute(
            select(day, func.count().filter(beacon), func.count().filter(c.source == "api"))
            .where(c.at >= since).group_by(day).order_by(day)
        )

        def top(col, *where, limit: int | None = None):
            n = func.count()
            query = select(col, n).where(c.at >= since, beacon, *where).group_by(col).order_by(desc(n), col)
            return self._session.execute(query.limit(limit) if limit else query).all()

        country = func.coalesce(c.country, UNKNOWN_COUNTRY)
        return VisitCounts(
            days=[VisitDay(day=d, visits=v, api_requests=a) for d, v, a in days],
            top_paths=[PathCount(path=p, count=n) for p, n in top(c.path, limit=paths)],
            top_referrers=[ReferrerCount(host=h, count=n)
                           for h, n in top(c.referrer_host, c.referrer_host.is_not(None), limit=referrers)],
            countries=[CountryCount(country=k, count=n) for k, n in top(country)],
        )

    def events_since(self, since: datetime, limit: int) -> list[AccessEvent]:
        c = _logs.c
        rows = self._session.execute(
            select(c.at, c.path, c.route, c.status, c.ip_hash, c.ip_prefix, c.country, c.ua, c.event,
                   c.detail["email_hash"].astext)
            .where(c.at >= since, (c.ip_hash.is_not(None)) | (c.ip_prefix.is_not(None)))
            .order_by(desc(c.at)).limit(limit)
        ).all()
        rows.reverse()  # 최근 limit줄을 읽고 시각순으로 돌린다
        return [AccessEvent(at=at, path=path, route=route, status=status, ip_hash=ip_hash, ip_prefix=prefix,
                            country=country, ua=ua, event=event, email_hash=email_hash)
                for at, path, route, status, ip_hash, prefix, country, ua, event, email_hash in rows]

    def recent_by_ip(self, ip_hash: str, limit: int) -> list[IpRequest]:
        c = _logs.c
        rows = self._session.execute(
            select(c.at, c.method, c.path, c.status, c.event, c.ua, c.country, c.source)
            .where(c.ip_hash == ip_hash).order_by(desc(c.at)).limit(limit)
        )
        return [IpRequest.model_validate(dict(r._mapping)) for r in rows]

    def top_ips(self, since: datetime, limit: int) -> list[IpCount]:
        c = _logs.c
        n = func.count()
        with self._session.begin_nested():  # 리소스 화면의 항목 격리(실패해도 요청 트랜잭션이 산다)
            rows = self._session.execute(
                select(c.ip_hash, c.ip_prefix, n)
                .where(c.at >= since, (c.ip_hash.is_not(None)) | (c.ip_prefix.is_not(None)))
                .group_by(c.ip_hash, c.ip_prefix).order_by(desc(n), c.ip_hash, c.ip_prefix).limit(limit)
            ).all()
        return [IpCount(ip_hash=h, ip_prefix=p, requests=k) for h, p, k in rows]
