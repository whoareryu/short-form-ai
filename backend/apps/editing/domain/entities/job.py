"""Job Aggregate 루트."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from apps.editing.domain.errors import InvalidStateTransition, InvalidValue, LeaseLost
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus

S = JobStatus
LEASE_EXPIRED = "lease expired"
QUEUE_TIMEOUT = "queue timeout"


class Job:
    """생성자는 `enqueue()`와 ORM 매퍼(복원)만 쓴다. payload는 생성 시 스냅숏이다."""

    def __init__(
        self,
        *,
        id: UUID,
        project_id: UUID,
        kind: JobKind,
        status: JobStatus,
        payload: Mapping[str, Any],
        attempts: int,
        max_attempts: int,
        worker_id: str | None,
        lease_expires_at: datetime | None,
        last_error: str | None,
        available_at: datetime,
        created_at: datetime,
        updated_at: datetime,
        claimed_at: datetime | None = None,
        llm_cost_usd: float | None = None,
    ) -> None:
        self._id = id
        self._project_id = project_id
        self._kind = kind
        self._status = status
        self._payload = dict(payload)
        self._attempts = attempts
        self._max_attempts = max_attempts
        self._worker_id = worker_id
        self._lease_expires_at = lease_expires_at
        self._last_error = last_error
        self._available_at = available_at
        self._created_at = created_at
        self._updated_at = updated_at
        self._claimed_at = claimed_at
        self._llm_cost_usd = llm_cost_usd

    @classmethod
    def enqueue(
        cls,
        *,
        job_id: UUID,
        project_id: UUID,
        kind: JobKind,
        payload: Mapping[str, Any],
        max_attempts: int,
        now: datetime,
    ) -> "Job":
        if max_attempts < 1:
            raise InvalidValue("max_attempts는 1 이상이어야 한다")
        return cls(
            id=job_id,
            project_id=project_id,
            kind=kind,
            status=S.QUEUED,
            payload=payload,
            attempts=0,
            max_attempts=max_attempts,
            worker_id=None,
            lease_expires_at=None,
            last_error=None,
            available_at=now,
            created_at=now,
            updated_at=now,
        )

    def _lease_expired(self, now: datetime) -> bool:
        return self._status == S.RUNNING and self._lease_expires_at is not None and self._lease_expires_at <= now

    def can_be_claimed(self, now: datetime) -> bool:
        if self._status == S.QUEUED:
            return self._available_at <= now
        return self._lease_expired(now) and self._attempts < self._max_attempts

    def is_expired_and_exhausted(self, now: datetime) -> bool:
        return self._lease_expired(now) and self._attempts >= self._max_attempts

    def is_queue_timed_out(self, now: datetime, timeout_seconds: int) -> bool:
        """queued로 받을 수 있게 된 뒤(available_at) timeout_seconds 넘게 아무도 받지 않았는지."""
        return self._status == S.QUEUED and self._available_at + timedelta(seconds=timeout_seconds) <= now

    def claim(self, worker_id: str, now: datetime, lease_seconds: int) -> None:
        if not self.can_be_claimed(now):
            raise InvalidStateTransition(f"받을 수 없는 작업({self._status})")
        self._claimed_at = now
        self._status = S.RUNNING
        self._worker_id = worker_id
        self._attempts += 1
        self._lease_expires_at = now + timedelta(seconds=lease_seconds)
        self._updated_at = now

    def ensure_owned_by(self, worker_id: str) -> None:
        """running이고 같은 작업자여야 한다. 리스가 만료됐어도 다른 작업자가 가져가기 전이면 허용한다."""
        if self._status != S.RUNNING or self._worker_id != worker_id:
            raise LeaseLost(f"이 작업자의 작업이 아니다(작업 상태: {self._status})")

    def is_succeeded_by(self, worker_id: str) -> bool:
        """같은 작업자가 이미 완료했는지. complete 재전송을 멱등 처리할 때 쓴다."""
        return self._status == S.SUCCEEDED and self._worker_id == worker_id

    def heartbeat(self, worker_id: str, now: datetime, lease_seconds: int) -> None:
        self.ensure_owned_by(worker_id)
        self._lease_expires_at = now + timedelta(seconds=lease_seconds)
        self._updated_at = now

    def succeed(self, worker_id: str, now: datetime, llm_cost_usd: float | None = None) -> None:
        """llm_cost_usd: 작업자가 알린 claude 비용(USD). 옛 작업자는 보내지 않아 None이다."""
        self.ensure_owned_by(worker_id)
        if llm_cost_usd is not None and llm_cost_usd < 0:
            raise InvalidValue("llm_cost_usd는 0 이상이어야 한다")
        self._llm_cost_usd = llm_cost_usd
        self._status = S.SUCCEEDED
        self._lease_expires_at = None
        self._updated_at = now

    def fail(self, worker_id: str, error: str, retryable: bool, now: datetime, *, backoff_seconds: int) -> bool:
        """재시도할 수 있으면 backoff_seconds * attempts 뒤에 받을 수 있게 queued로 돌리고 True."""
        self.ensure_owned_by(worker_id)
        self._last_error = error
        self._lease_expires_at = None
        self._updated_at = now
        if retryable and self._attempts < self._max_attempts:
            self._status = S.QUEUED
            self._worker_id = None
            self._available_at = now + timedelta(seconds=backoff_seconds * self._attempts)
            return True
        self._status = S.FAILED
        return False

    def expire(self, now: datetime) -> None:
        if not self.is_expired_and_exhausted(now):
            raise InvalidStateTransition("만료되고 시도가 소진된 작업만 정리한다")
        self._status = S.FAILED
        self._last_error = LEASE_EXPIRED
        self._lease_expires_at = None
        self._updated_at = now

    def time_out_in_queue(self, now: datetime, timeout_seconds: int) -> None:
        """대기 기한을 넘긴 queued 작업을 실패로 정리한다(작업자가 없거나 밀려 받지 못했다)."""
        if not self.is_queue_timed_out(now, timeout_seconds):
            raise InvalidStateTransition("대기 기한을 넘긴 queued 작업만 정리한다")
        self._status = S.FAILED
        self._last_error = QUEUE_TIMEOUT
        self._updated_at = now

    # 읽기 전용
    @property
    def id(self) -> UUID:
        return self._id

    @property
    def project_id(self) -> UUID:
        return self._project_id

    @property
    def kind(self) -> JobKind:
        return self._kind

    @property
    def status(self) -> JobStatus:
        return self._status

    @property
    def payload(self) -> dict[str, Any]:
        return dict(self._payload)

    @property
    def attempts(self) -> int:
        return self._attempts

    @property
    def max_attempts(self) -> int:
        return self._max_attempts

    @property
    def worker_id(self) -> str | None:
        return self._worker_id

    @property
    def lease_expires_at(self) -> datetime | None:
        return self._lease_expires_at

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def available_at(self) -> datetime:
        return self._available_at

    @property
    def created_at(self) -> datetime:
        return self._created_at

    @property
    def updated_at(self) -> datetime:
        return self._updated_at

    @property
    def claimed_at(self) -> datetime | None:
        """마지막으로 작업자가 받은 시각. 한 번도 받지 않았으면 None."""
        return self._claimed_at

    @property
    def llm_cost_usd(self) -> float | None:
        """성공한 시도의 claude 비용(USD). 옛 작업자이거나 아직 끝나지 않았으면 None."""
        return self._llm_cost_usd
