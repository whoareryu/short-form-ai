"""받기 → 처리 → 보고 반복(docs/design/worker-runner.md 3장). 한 번에 작업 하나만 처리한다."""

import logging
import threading
from collections.abc import Callable

import httpx

from runner.client import ApiError, JobsClient, LeaseLost
from runner.handlers import Handler
from runner.jobs import Context, Job, Retryable

log = logging.getLogger("runner")

BACKOFF_START = 5.0
BACKOFF_MAX = 60.0
COMPLETE_TRIES = 3


class Unauthorized(RuntimeError):
    """작업자 토큰이 틀렸다. 고칠 때까지 돌 이유가 없으니 멈춘다."""


class Worker:
    def __init__(self, client: JobsClient, handlers: dict[str, Handler], *, kinds: list[str] | None = None,
                 poll_seconds: float = 5.0, heartbeat_seconds: float = 300.0,
                 sleep: Callable[[float], None] | None = None) -> None:
        self.client = client
        self.handlers = handlers
        self.kinds = sorted(k for k in (kinds or handlers) if k in handlers)
        if not self.kinds:
            raise ValueError(f"처리할 수 있는 작업 종류가 없다(처리기: {sorted(handlers)})")
        self.poll_seconds = poll_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self.stopping = threading.Event()
        self._sleep = sleep or self.stopping.wait  # 종료 신호가 오면 쉬던 중에도 바로 깬다

    def stop(self) -> None:
        """새 작업을 받지 않는다. 처리 중인 작업은 끝내고 보고한다."""
        self.stopping.set()

    def run(self) -> None:
        backoff = BACKOFF_START
        log.info("작업자 시작: id=%s 종류=%s", self.client.worker_id, ",".join(self.kinds))
        while not self.stopping.is_set():
            try:
                worked = self.run_once()
                backoff = BACKOFF_START
                if not worked:
                    self._sleep(self.poll_seconds)
            except Unauthorized:
                raise
            except (httpx.TransportError, ApiError) as e:
                log.warning("작업 받기 실패(%s). %.0f초 뒤 다시", e, backoff)
                self._sleep(backoff)
                backoff = min(backoff * 2, BACKOFF_MAX)
        log.info("작업자 종료")

    def run_once(self) -> bool:
        """작업 하나를 받아 처리한다. 받을 작업이 없으면 False."""
        try:
            data = self.client.claim(self.kinds)
        except ApiError as e:
            if e.status == 401:
                raise Unauthorized("WORKER_TOKEN이 백엔드 값과 다르다") from e
            raise
        if data is None:
            return False
        job = Job(job_id=data["job_id"], project_id=data["project_id"], kind=data["kind"],
                  attempt=data["attempt"], payload=data["payload"], source_url=data.get("source_url"))
        log.info("작업 받음: %s %s (시도 %d)", job.kind, job.job_id, job.attempt)
        try:
            self._process(job)
        except LeaseLost as e:
            log.warning("작업 %s를 다른 작업자가 가져갔다(%s). 버린다", job.job_id, e.detail)
        return True

    def _process(self, job: Job) -> None:
        done = threading.Event()
        beat = threading.Thread(target=self._heartbeat, args=(job, done), daemon=True)
        beat.start()
        try:
            ctx = Context(job, lambda put, get: self.client.artifact_urls(job.job_id, put, get))
            result = self.handlers[job.kind](job, ctx)
        except LeaseLost:
            raise
        except Retryable as e:
            self._fail(job, str(e), retryable=True)
            return
        except Exception as e:  # noqa: BLE001  처리기의 어떤 실패도 작업 실패로 보고한다
            log.exception("처리 실패: %s", job.job_id)
            self._fail(job, f"{type(e).__name__}: {e}", retryable=False)
            return
        finally:
            done.set()
            beat.join()
        self._complete(job, result)

    def _heartbeat(self, job: Job, done: threading.Event) -> None:
        while not done.wait(self.heartbeat_seconds):
            try:
                res = self.client.heartbeat(job.job_id)
            except LeaseLost:
                log.warning("작업 %s 리스를 잃었다", job.job_id)
                return
            except (httpx.TransportError, ApiError) as e:
                log.warning("heartbeat 실패(%s). 다음 간격에 다시", e)
                continue
            if res.get("source_url"):  # 저장소 장애면 null이 온다. 그때는 이전 URL을 쓴다
                job.source_url = res["source_url"]

    def _complete(self, job: Job, result: dict) -> None:
        for i in range(COMPLETE_TRIES):
            try:
                self.client.complete(job.job_id, result)
                log.info("작업 완료: %s", job.job_id)
                return
            except ApiError as e:
                if isinstance(e, LeaseLost):
                    raise
                if e.status == 422:  # 결과가 계약을 어겼다: 처리기 버그
                    log.error("결과 거부(%s): %s", e.error, e.detail)
                    self._fail(job, f"결과가 계약을 어겼다: {e.detail}", retryable=False)
                    return
                if e.status < 500:
                    self._give_up(job, f"complete 거부: {e}", retryable=False)
                    return
                last: Exception = e
            except httpx.TransportError as e:  # 같은 결과를 다시 보내도 안전하다(계약 2장)
                last = e
            if i < COMPLETE_TRIES - 1:
                self._sleep(BACKOFF_START * (i + 1))
        # 5xx·연결 오류가 끝까지 이어졌다: 저장소·서버 일시 장애로 보고 다시 시도하게 한다
        self._give_up(job, f"complete {COMPLETE_TRIES}번 실패: {type(last).__name__}: {last}", retryable=True)

    def _give_up(self, job: Job, error: str, *, retryable: bool) -> None:
        """complete를 못 보낸 작업을 fail로 돌린다. fail도 못 보내면 리스 만료에 맡긴다."""
        log.error("complete 보내기 실패: %s %s", job.job_id, error[:200])
        try:
            self._fail(job, error, retryable=retryable)
        except (httpx.TransportError, ApiError) as e:
            log.error("fail 보내기도 실패(%s). 리스 만료 뒤 다시 처리된다: %s", e, job.job_id)

    def _fail(self, job: Job, error: str, *, retryable: bool) -> None:
        log.warning("작업 실패 보고: %s retryable=%s %s", job.job_id, retryable, error[:200])
        self.client.fail(job.job_id, error, retryable)
