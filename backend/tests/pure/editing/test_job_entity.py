"""Job 상태 머신 테스트."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from apps.editing.domain.entities.job import Job
from apps.editing.domain.errors import InvalidStateTransition, InvalidValue, LeaseLost
from apps.editing.domain.value_objects.statuses import JobKind, JobStatus

T0 = datetime(2026, 1, 1, tzinfo=UTC)
LEASE = 60


def later(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def new_job(max_attempts: int = 2) -> Job:
    return Job.enqueue(job_id=uuid4(), project_id=uuid4(), kind=JobKind.PREPROCESS,
                       payload={"a": 1}, max_attempts=max_attempts, now=T0)


def running(max_attempts: int = 2) -> Job:
    job = new_job(max_attempts)
    job.claim("w1", T0, LEASE)
    return job


def test_enqueue():
    payload = {"a": 1}
    job = Job.enqueue(job_id=uuid4(), project_id=uuid4(), kind=JobKind.PLAN, payload=payload,
                      max_attempts=3, now=T0)
    payload["b"] = 2
    assert job.status == JobStatus.QUEUED and job.payload == {"a": 1}
    assert job.attempts == 0 and job.max_attempts == 3 and job.worker_id is None
    assert job.lease_expires_at is None and job.last_error is None
    assert job.created_at == job.updated_at == job.available_at == T0
    with pytest.raises(InvalidValue):
        Job.enqueue(job_id=uuid4(), project_id=uuid4(), kind=JobKind.PLAN, payload={},
                    max_attempts=0, now=T0)


def test_claim():
    job = new_job()
    assert job.can_be_claimed(T0)
    job.claim("w1", T0, LEASE)
    assert job.status == JobStatus.RUNNING and job.worker_id == "w1" and job.attempts == 1
    assert job.lease_expires_at == later(LEASE)
    assert not job.can_be_claimed(later(10))
    with pytest.raises(InvalidStateTransition):
        job.claim("w2", later(10), LEASE)


def test_expired_lease_can_be_reclaimed_while_attempts_remain():
    job = running(max_attempts=2)
    assert job.can_be_claimed(later(LEASE))
    assert not job.is_expired_and_exhausted(later(LEASE))
    job.claim("w2", later(LEASE), LEASE)
    assert job.worker_id == "w2" and job.attempts == 2
    with pytest.raises(LeaseLost):
        job.heartbeat("w1", later(LEASE + 1), LEASE)


def test_expired_and_exhausted():
    job = running(max_attempts=1)
    assert not job.is_expired_and_exhausted(later(LEASE - 1))
    with pytest.raises(InvalidStateTransition):
        job.expire(later(LEASE - 1))
    assert job.is_expired_and_exhausted(later(LEASE))
    assert not job.can_be_claimed(later(LEASE))
    with pytest.raises(InvalidStateTransition):
        job.claim("w2", later(LEASE), LEASE)
    job.expire(later(LEASE))
    assert job.status == JobStatus.FAILED and job.last_error == "lease expired"
    assert job.lease_expires_at is None


def test_queued_job_is_not_expired():
    assert not new_job().is_expired_and_exhausted(later(10_000))


def test_heartbeat_extends_lease():
    job = running()
    job.heartbeat("w1", later(30), LEASE)
    assert job.lease_expires_at == later(30 + LEASE) and job.updated_at == later(30)


OWNER_ACTIONS = [
    lambda j, w, t: j.heartbeat(w, t, LEASE),
    lambda j, w, t: j.succeed(w, t),
    lambda j, w, t: j.fail(w, "e", True, t, backoff_seconds=0),
    lambda j, w, t: j.ensure_owned_by(w),
]


@pytest.mark.parametrize("action", OWNER_ACTIONS)
def test_ownership_required(action):
    with pytest.raises(LeaseLost):
        action(running(), "other", later(1))
    with pytest.raises(LeaseLost, match="queued"):
        action(new_job(), "w1", later(1))  # running 아님, 메시지에 현재 상태
    job = running()
    job.claim("w2", later(LEASE), LEASE)  # 만료 후 다른 작업자가 가져갔다
    with pytest.raises(LeaseLost):
        action(job, "w1", later(LEASE + 1))


@pytest.mark.parametrize("action", OWNER_ACTIONS)
def test_expired_lease_still_owned_until_reclaimed(action):
    action(running(), "w1", later(LEASE + 5))


def test_is_succeeded_by():
    job = running()
    assert not job.is_succeeded_by("w1")
    job.succeed("w1", later(1))
    assert job.is_succeeded_by("w1") and not job.is_succeeded_by("w2")


def test_succeed_releases_lease():
    job = running()
    job.succeed("w1", later(1))
    assert job.status == JobStatus.SUCCEEDED and job.lease_expires_at is None
    with pytest.raises(LeaseLost):
        job.succeed("w1", later(2))


def test_succeed_keeps_llm_cost_and_none_for_old_worker():
    job = running()
    job.succeed("w1", later(1), llm_cost_usd=0.25)
    assert job.llm_cost_usd == 0.25
    old = running()
    old.succeed("w1", later(1))
    assert old.llm_cost_usd is None
    with pytest.raises(InvalidValue):
        running().succeed("w1", later(1), llm_cost_usd=-0.01)


def test_fail_retryable_requeues_with_backoff():
    job = running(max_attempts=3)
    assert job.fail("w1", "oops", True, later(1), backoff_seconds=30) is True
    assert job.status == JobStatus.QUEUED and job.last_error == "oops"
    assert job.worker_id is None and job.lease_expires_at is None
    assert job.available_at == later(1 + 30)  # 30 * attempts(1)
    assert not job.can_be_claimed(later(30))
    assert job.can_be_claimed(later(31))
    job.claim("w2", later(31), LEASE)
    job.fail("w2", "oops", True, later(40), backoff_seconds=30)
    assert job.available_at == later(40 + 60)  # 30 * attempts(2)


def test_fail_retryable_but_exhausted():
    job = running(max_attempts=1)
    assert job.fail("w1", "oops", True, later(1), backoff_seconds=30) is False
    assert job.status == JobStatus.FAILED


def test_fail_not_retryable():
    job = running(max_attempts=5)
    assert job.fail("w1", "bad", False, later(1), backoff_seconds=30) is False
    assert job.status == JobStatus.FAILED and job.last_error == "bad"
    assert not job.can_be_claimed(later(1000))


def test_state_is_read_only():
    with pytest.raises(AttributeError):
        new_job().status = JobStatus.FAILED  # type: ignore[misc]


def test_claim_records_claimed_at():
    job = new_job()
    assert job.claimed_at is None
    job.claim("w1", later(5), LEASE)
    assert job.claimed_at == later(5)


def test_queue_timeout_counts_from_available_at():
    job = new_job()
    assert not job.is_queue_timed_out(later(99), 100)
    assert job.is_queue_timed_out(later(100), 100)
    with pytest.raises(InvalidStateTransition):
        job.time_out_in_queue(later(99), 100)
    job.time_out_in_queue(later(100), 100)
    assert job.status == JobStatus.FAILED and job.last_error == "queue timeout"


def test_queue_timeout_waits_for_backoff_and_skips_running():
    job = running()
    assert not job.is_queue_timed_out(later(1000), 100)  # running은 리스로 정리한다
    job.fail("w1", "x", True, later(1), backoff_seconds=30)  # later(31)부터 받을 수 있다
    assert not job.is_queue_timed_out(later(130), 100)
    assert job.is_queue_timed_out(later(131), 100)
