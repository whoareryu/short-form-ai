"""인사이트 유스케이스 입출력(설계 3장 중 이미 있는 데이터만)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

InsightRangeKey = Literal["today", "7d", "30d"]


class DailyCount(BaseModel):
    day: date  # 한국 날짜
    signups: int = 0
    video_projects: int = 0
    photo_projects: int = 0


class ProjectTotals(BaseModel):
    projects: int
    video_projects: int
    photo_projects: int
    done: int
    failed: int
    uploaded_bytes: int


class FailureCount(BaseModel):
    failed_stage: str | None
    failure_code: str | None
    count: int


class RetryCount(BaseModel):
    retry_count: int
    projects: int


class JobStageStats(BaseModel):
    """작업 종류별. 시간은 초. 표본이 없으면 None."""

    kind: str
    jobs: int
    succeeded: int
    failed: int
    pending: int  # queued + running
    retried: int  # attempts > 1
    wait_p50: float | None  # claimed_at - created_at, 첫 시도에 받은 작업만
    wait_p90: float | None
    run_p50: float | None  # 성공 작업 updated_at - claimed_at(마지막 시도)
    run_p90: float | None


class ServiceMetrics(BaseModel):
    """읽기 포트가 돌려주는 값. 일별 값은 있는 날만 들어 있다."""

    signups: int
    active_users_7d: int
    totals: ProjectTotals
    daily: list[DailyCount]
    failures: list[FailureCount]
    retries: list[RetryCount]
    jobs: list[JobStageStats]


class ServiceInsights(ServiceMetrics):
    range: InsightRangeKey
    since: datetime
    completion_rate: float | None  # done / (done + failed)


class WeeklyReport(BaseModel):
    week: str
    start: str
    end: str
    posts: int
    linked: int
    baseline_views: float | None
    suggest: dict[str, str | None]


class WeeklyReports(BaseModel):
    connected: bool  # 보고 폴더가 붙어 있는지(운영 볼륨)
    reports: list[WeeklyReport]
