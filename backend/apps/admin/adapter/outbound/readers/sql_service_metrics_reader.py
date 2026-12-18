"""서비스 지표를 SQL로 센다. 일별 값은 한국 날짜로 묶는다."""

from datetime import datetime, timedelta

from sqlalchemy import Date, case, cast, exists, extract, func, or_, select
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.readers._tables import PHOTO_KINDS, jobs, projects, users
from apps.admin.app.dtos.insight_dtos import (
    DailyCount,
    FailureCount,
    JobStageStats,
    ProjectTotals,
    RetryCount,
    ServiceMetrics,
)
from apps.admin.app.ports.output.service_metrics_reader import ServiceMetricsReader

ACTIVE_DAYS = 7


def _kst_day(col):
    return cast(func.timezone("Asia/Seoul", col), Date)


def _percentile(fraction: float, seconds):
    return func.percentile_cont(fraction).within_group(seconds)


class SqlServiceMetricsReader(ServiceMetricsReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def read(self, since: datetime, now: datetime) -> ServiceMetrics:
        return ServiceMetrics(
            signups=self._session.scalar(select(func.count()).where(users.c.created_at >= since)) or 0,
            active_users_7d=self._active_users(now - timedelta(days=ACTIVE_DAYS)),
            totals=self._totals(since),
            daily=self._daily(since),
            failures=self._failures(since),
            retries=self._retries(since),
            jobs=self._jobs(since),
        )

    def _active_users(self, after: datetime) -> int:
        touched = exists().where(projects.c.owner_id == users.c.id, projects.c.updated_at >= after)
        return self._session.scalar(select(func.count()).where(or_(users.c.last_login_at >= after, touched))) or 0

    def _totals(self, since: datetime) -> ProjectTotals:
        row = self._session.execute(
            select(
                func.count().label("projects"),
                func.count().filter(projects.c.kind == "video").label("video_projects"),
                func.count().filter(projects.c.kind.in_(PHOTO_KINDS)).label("photo_projects"),
                func.count().filter(projects.c.status == "done").label("done"),
                func.count().filter(projects.c.status == "failed").label("failed"),
                func.coalesce(func.sum(projects.c.size_bytes), 0).label("uploaded_bytes"),
            ).where(projects.c.created_at >= since)
        ).one()
        return ProjectTotals(**{k: int(v) for k, v in row._mapping.items()})

    def _daily(self, since: datetime) -> list[DailyCount]:
        days: dict = {}
        signups = select(_kst_day(users.c.created_at).label("day"), func.count().label("n")).where(
            users.c.created_at >= since).group_by("day")
        for day, n in self._session.execute(signups):
            days.setdefault(day, DailyCount(day=day)).signups = n
        made = select(_kst_day(projects.c.created_at).label("day"), projects.c.kind, func.count().label("n")).where(
            projects.c.created_at >= since).group_by("day", projects.c.kind)
        for day, kind, n in self._session.execute(made):
            entry = days.setdefault(day, DailyCount(day=day))
            if kind == "video":
                entry.video_projects = n
            elif kind in PHOTO_KINDS:
                entry.photo_projects += n
        return [days[d] for d in sorted(days)]

    def _failures(self, since: datetime) -> list[FailureCount]:
        rows = self._session.execute(
            select(projects.c.failed_stage, projects.c.failure_code, func.count().label("count"))
            .where(projects.c.created_at >= since, projects.c.status == "failed")
            .group_by(projects.c.failed_stage, projects.c.failure_code)
            .order_by(func.count().desc())
        )
        return [FailureCount(**r._mapping) for r in rows]

    def _retries(self, since: datetime) -> list[RetryCount]:
        rows = self._session.execute(
            select(projects.c.retry_count, func.count().label("projects"))
            .where(projects.c.created_at >= since)
            .group_by(projects.c.retry_count)
            .order_by(projects.c.retry_count)
        )
        return [RetryCount(**r._mapping) for r in rows]

    def _jobs(self, since: datetime) -> list[JobStageStats]:
        # 대기: 첫 시도에 받은 작업만(재시도된 작업의 claimed_at은 마지막 시도라 앞선 처리 시간이 섞인다).
        # claimed_at은 2026-12-14부터 있어 그 전 행은 NULL이고 percentile이 NULL을 뺀다
        wait = case(
            (jobs.c.attempts == 1, extract("epoch", jobs.c.claimed_at - jobs.c.created_at)), else_=None)
        run = case(
            (jobs.c.status == "succeeded", extract("epoch", jobs.c.updated_at - jobs.c.claimed_at)), else_=None)
        rows = self._session.execute(
            select(
                jobs.c.kind,
                func.count().label("jobs"),
                func.count().filter(jobs.c.status == "succeeded").label("succeeded"),
                func.count().filter(jobs.c.status == "failed").label("failed"),
                func.count().filter(jobs.c.status.in_(("queued", "running"))).label("pending"),
                func.count().filter(jobs.c.attempts > 1).label("retried"),
                _percentile(0.5, wait).label("wait_p50"),
                _percentile(0.9, wait).label("wait_p90"),
                _percentile(0.5, run).label("run_p50"),
                _percentile(0.9, run).label("run_p90"),
            )
            .where(jobs.c.created_at >= since)
            .group_by(jobs.c.kind)
            .order_by(jobs.c.kind)
        )
        return [JobStageStats(**r._mapping) for r in rows]
