"""Job Aggregate 루트."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from apps.editing.domain.errors import InvalidStateTransition, InvalidValue, LeaseLost
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus

S = JobStatus
LEASE_EXPIRED = "lease expired"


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
        created_at: datetime,
        updated_at: datetime,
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
        self._created_at = created_at
        self._updated_at = updated_at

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
            created_at=now,
            updated_at=now,
        )

    def _lease_expired(self, now: datetime) -> bool:
        return self._status == S.RUNNING and self._lease_expires_at is not None and self._lease_expires_at <= now

    def can_be_claimed(self, now: datetime) -> bool:
        if self._status == S.QUEUED:
            return True
        return self._lease_expired(now) and self._attempts < self._max_attempts

    def is_expired_and_exhausted(self, now: datetime) -> bool:
        return self._lease_expired(now) and self._attempts >= self._max_attempts

    def claim(self, worker_id: str, now: datetime, lease_seconds: int) -> None:
        if not self.can_be_claimed(now):
            raise InvalidStateTransition(f"받을 수 없는 작업({self._status})")
        self._status = S.RUNNING
        self._worker_id = worker_id
        self._attempts += 1
        self._lease_expires_at = now + timedelta(seconds=lease_seconds)
        self._updated_at = now

    def ensure_owned_by(self, worker_id: str, now: datetime) -> None:
        """running이고 같은 작업자이며 리스가 남아 있어야 한다."""
        if self._status != S.RUNNING or self._worker_id != worker_id or self._lease_expired(now):
            raise LeaseLost("이 작업자의 리스가 아니다")

    def heartbeat(self, worker_id: str, now: datetime, lease_seconds: int) -> None:
        self.ensure_owned_by(worker_id, now)
        self._lease_expires_at = now + timedelta(seconds=lease_seconds)
        self._updated_at = now

    def succeed(self, worker_id: str, now: datetime) -> None:
        self.ensure_owned_by(worker_id, now)
        self._status = S.SUCCEEDED
        self._lease_expires_at = None
        self._updated_at = now

    def fail(self, worker_id: str, error: str, retryable: bool, now: datetime) -> bool:
        """재시도할 수 있으면 queued로 돌리고 True."""
        self.ensure_owned_by(worker_id, now)
        self._last_error = error
        self._lease_expires_at = None
        self._updated_at = now
        if retryable and self._attempts < self._max_attempts:
            self._status = S.QUEUED
            self._worker_id = None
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
    def created_at(self) -> datetime:
        return self._created_at

    @property
    def updated_at(self) -> datetime:
        return self._updated_at
