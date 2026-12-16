"""방문·감지 유스케이스 입출력(docs/design/admin-dashboard.md 4장·5장)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

VisitRangeKey = Literal["today", "7d", "30d"]
LevelKey = Literal["high", "warning", "info"]


class VisitDay(BaseModel):
    day: date  # 한국 날짜
    visits: int = 0  # 화면 비콘 수
    api_requests: int = 0  # source=api 수


class PathCount(BaseModel):
    path: str
    count: int


class ReferrerCount(BaseModel):
    host: str
    count: int


class CountryCount(BaseModel):
    country: str  # 모르면 "??"
    count: int


class VisitCounts(BaseModel):
    """읽기 포트가 돌려주는 값. days는 줄이 있는 날만 들어 있다."""

    days: list[VisitDay]
    top_paths: list[PathCount]
    top_referrers: list[ReferrerCount]
    countries: list[CountryCount]


class Visits(VisitCounts):
    range: VisitRangeKey
    since: datetime


class RuleInfo(BaseModel):
    id: str
    name: str
    level: LevelKey
    condition: str


class SecurityFinding(BaseModel):
    rule: str
    level: LevelKey
    ip_hash: str | None
    ip_prefix: str | None
    country: str | None
    first_at: datetime
    last_at: datetime
    count: int
    sample_paths: list[str]
    ua: str | None


class LevelCounts(BaseModel):
    high: int = 0
    warning: int = 0
    info: int = 0


class SecurityReport(BaseModel):
    hours: int
    since: datetime
    counts: LevelCounts
    rules: list[RuleInfo]
    findings: list[SecurityFinding]
    truncated: bool = False


class IpRequest(BaseModel):
    at: datetime
    method: str
    path: str
    status: int
    event: str | None
    ua: str | None
    country: str | None
    source: str


class IpRequests(BaseModel):
    ip_hash: str
    rows: list[IpRequest]
