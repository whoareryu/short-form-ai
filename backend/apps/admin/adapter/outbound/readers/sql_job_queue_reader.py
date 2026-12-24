"""editing_jobs를 테이블 이름으로 읽는다(읽기 전용, editing BC를 import하지 않는다).

관리 BC만의 예외다(docs/ARCHITECTURE.md 4절). 작업자 흔적은 claim(claimed_at), heartbeat(running 작업의 updated_at),
성공 보고(succeeded 작업의 updated_at)뿐이다. 빈 폴링은 어디에도 남지 않는다.
읽기마다 savepoint를 둔다: 한 질의가 실패해도 요청 트랜잭션이 깨지지 않아 같은 세션의 다른 항목은 읽힌다.
"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.readers._tables import jobs
from apps.admin.app.dtos.resource_dtos import WorkerActivity
from apps.admin.app.ports.output.job_queue_reader import JobQueueReader

_RUNNING = jobs.c.status == "running"


class SqlJobQueueReader(JobQueueReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def status_counts(self) -> dict[str, int]:
        with self._session.begin_nested():
            rows = self._session.execute(select(jobs.c.status, func.count()).group_by(jobs.c.status)).all()
        return {status: n for status, n in rows}

    def oldest_queued_created_at(self) -> datetime | None:
        with self._session.begin_nested():
            return self._session.scalar(select(func.min(jobs.c.created_at)).where(jobs.c.status == "queued"))

    def worker_activity(self) -> WorkerActivity:
        with self._session.begin_nested():
            return self._worker_activity()

    def _worker_activity(self) -> WorkerActivity:
        c = jobs.c
        claimed, heartbeat, finished, running, live = self._session.execute(select(
            func.max(c.claimed_at),
            func.max(c.updated_at).filter(_RUNNING),
            func.max(c.updated_at).filter(c.status == "succeeded", c.worker_id.is_not(None)),
            func.count().filter(_RUNNING),
            func.count().filter(_RUNNING, c.lease_expires_at > func.now()),
        )).one()
        workers = self._session.scalars(
            select(c.worker_id).where(_RUNNING, c.worker_id.is_not(None)).distinct().order_by(c.worker_id)
        ).all()
        return WorkerActivity(last_claimed_at=claimed, last_heartbeat_at=heartbeat, last_finished_at=finished,
                              running_jobs=running, live_leases=live, worker_ids=list(workers))
