"""받기 → 처리 → 보고 반복(docs/design/worker-runner.md 3장). 한 번에 작업 하나만 처리한다."""

import logging
import os
import signal
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager

import httpx

from llm.claude_cli import take_llm_cost
from runner.client import ApiError, JobsClient, LeaseLost
from runner.gpu_lock import gpu_lock
from runner.handlers import Handler
from runner.jobs import Context, Job, Rejected, Retryable
from runner.redact import redact_urls

log = logging.getLogger("runner")

BACKOFF_START = 5.0
BACKOFF_MAX = 60.0
COMPLETE_TRIES = 3

# 작업 종류별 최대 실행 시간(초). 넘기면 fail(retryable=true)을 보내고 프로세스를 끝낸다
DEADLINES = {"preprocess": 90 * 60, "analyze": 90 * 60, "render": 90 * 60,
             "plan": 30 * 60, "compose": 15 * 60, "promo_render": 30 * 60,
             "diary_compose": 60 * 60, "diary_render": 30 * 60}
DEFAULT_DEADLINE = 90 * 60
EXIT_TIMEOUT = 70  # 0이 아니어야 systemd(Restart=on-failure)가 다시 띄운다

# 처리기 예외 문구에 이것이 있으면 GPU 메모리 부족으로 보고 다시 시도하게 한다(소문자로 비교)
CUDA_OOM_MARKERS = (
    "cuda out of memory",  # torch
    "outofmemoryerror",  # torch.cuda.OutOfMemoryError 이름
    "cuda_error_out_of_memory",  # CUDA 드라이버 API
    "cudaerrormemoryallocation",  # CUDA 런타임 API
    "cuda failed with error out of memory",  # ctranslate2(faster-whisper)
    "cuda failure 2: out of memory",  # onnxruntime CUDA 실행기
    "failed to allocate memory for requested buffer",  # onnxruntime BFCArena
    "cublas_status_alloc_failed",
    "cudnn_status_alloc_failed",
)


class Unauthorized(RuntimeError):
    """작업자 토큰이 틀렸다. 고칠 때까지 돌 이유가 없으니 멈춘다."""


def is_cuda_oom(e: BaseException) -> bool:
    """예외(감싼 원인 포함)가 CUDA 메모리 부족인지 본다."""
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        text = f"{type(e).__name__}: {e}".lower()
        if any(m in text for m in CUDA_OOM_MARKERS):
            return True
        e = e.__cause__ or e.__context__
    return False


def _kill_descendants() -> None:
    """이 프로세스가 띄운 자식·손자 프로세스(ffmpeg, claude 등)를 SIGKILL한다. /proc가 없으면(맥) 건너뛴다."""
    children: dict[int, list[int]] = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat") as f:
                stat = f.read()
        except OSError:
            continue
        ppid = int(stat.rsplit(")", 1)[1].split()[1])  # 이름에 공백·괄호가 있어도 ")" 뒤에서 센다
        children.setdefault(ppid, []).append(int(name))
    todo, found = [os.getpid()], []
    while todo:
        for pid in children.get(todo.pop(), []):
            found.append(pid)
            todo.append(pid)
    for pid in found:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def hard_exit(code: int = EXIT_TIMEOUT) -> None:
    """스레드 안의 처리기는 안전하게 멈출 수 없어 프로세스째 끝낸다. 자식 프로세스를 먼저 정리한다."""
    _kill_descendants()
    logging.shutdown()
    os._exit(code)


class Worker:
    def __init__(self, client: JobsClient, handlers: dict[str, Handler], *, kinds: list[str] | None = None,
                 poll_seconds: float = 5.0, heartbeat_seconds: float = 300.0,
                 sleep: Callable[[float], None] | None = None, deadlines: dict[str, float] | None = None,
                 exit: Callable[[int], None] = hard_exit,
                 lock: Callable[[], AbstractContextManager] = gpu_lock,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.client = client
        self.handlers = handlers
        self.kinds = sorted(k for k in (kinds or handlers) if k in handlers)
        if not self.kinds:
            raise ValueError(f"처리할 수 있는 작업 종류가 없다(처리기: {sorted(handlers)})")
        self.poll_seconds = poll_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self.stopping = threading.Event()
        self._sleep = sleep or self.stopping.wait  # 종료 신호가 오면 쉬던 중에도 바로 깬다
        self.deadlines = {**DEADLINES, **(deadlines or {})}
        self._exit = exit
        self._lock = lock
        self._clock = clock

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
        done, timed_out = threading.Event(), threading.Event()
        beat = threading.Thread(target=self._heartbeat, args=(job, done, timed_out), daemon=True)
        beat.start()
        take_llm_cost()  # 앞 작업에서 남은 값을 비운다
        try:
            ctx = Context(job, lambda put, get: self.client.artifact_urls(job.job_id, put, get), remote=True)
            with self._lock():  # 잠금을 기다리는 동안에도 heartbeat와 기한은 돈다
                result = self.handlers[job.kind](job, ctx)
        except LeaseLost:
            raise
        except Retryable as e:
            if not timed_out.is_set():
                self._fail(job, str(e), retryable=True)
            return
        except Rejected as e:  # 입력 자체를 받을 수 없다: 다시 하지 않고 사유를 알린다
            if not timed_out.is_set():
                self._fail(job, str(e), retryable=False, reason=e.reason)
            return
        except Exception as e:  # noqa: BLE001  처리기의 어떤 실패도 작업 실패로 보고한다
            if timed_out.is_set():
                return
            log.exception("처리 실패: %s", job.job_id)
            # GPU 메모리 부족은 다른 GPU 작업이 끝나면 풀릴 수 있어 다시 시도하게 한다
            self._fail(job, f"{type(e).__name__}: {e}", retryable=is_cuda_oom(e))
            return
        finally:
            done.set()
            beat.join()
        if timed_out.is_set():  # 시간 초과로 이미 fail을 보냈다(테스트에서 끝내기를 가짜로 바꿨을 때만 온다)
            return
        # 계약 4장 선택 키: 이 작업의 claude 비용 합(USD). LLM을 부르지 않았거나 로컬만 불렀으면 0
        self._complete(job, {**result, "llm_cost_usd": round(take_llm_cost(), 6)})

    def _heartbeat(self, job: Job, done: threading.Event, timed_out: threading.Event) -> None:
        limit = self.deadlines.get(job.kind, DEFAULT_DEADLINE)
        deadline = self._clock() + limit
        next_beat = self._clock() + self.heartbeat_seconds
        while not done.wait(max(0.0, min(next_beat, deadline) - self._clock())):
            if self._clock() >= deadline:
                self._time_out(job, limit, timed_out)
                return
            if self._clock() < next_beat:
                continue
            next_beat = self._clock() + self.heartbeat_seconds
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

    def _time_out(self, job: Job, limit: float, timed_out: threading.Event) -> None:
        """기한을 넘겼다: 리스 연장을 멈추고 fail을 보낸 뒤 프로세스를 끝낸다."""
        timed_out.set()
        error = f"작업 시간 초과({job.kind} {limit / 60:g}분)"
        log.error("%s: %s. 프로세스를 끝낸다", error, job.job_id)
        try:
            self._fail(job, error, retryable=True)
        except (httpx.TransportError, ApiError) as e:
            log.error("fail 보내기도 실패(%s). 리스 만료 뒤 다시 처리된다: %s", e, job.job_id)
        self._exit(EXIT_TIMEOUT)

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

    def _fail(self, job: Job, error: str, *, retryable: bool, reason: str | None = None) -> None:
        error = redact_urls(error)  # 오류 문구에 섞인 서명 주소의 쿼리를 백엔드·로그로 내보내지 않는다
        log.warning("작업 실패 보고: %s retryable=%s reason=%s %s", job.job_id, retryable, reason, error[:200])
        self.client.fail(job.job_id, error, retryable, reason)
