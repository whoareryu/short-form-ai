"""GPU 잠금: 작업자와 devlog·studio 생성이 GPU를 동시에 쓰지 않게 한다(docs/design/worker-runner.md 3장).

잠금 파일에 fcntl.flock 배타 잠금을 건다. 다른 쪽이 잡고 있으면 놓을 때까지 기다린다.
프로세스가 죽으면 커널이 잠금을 풀어 준다. 같은 스레드에서 다시 잡으면(작업자 안의 로컬 LLM 호출) 기다리지 않고
지나가고, 가장 바깥 with가 끝날 때 놓는다. 경로는 CUTPICK_GPU_LOCK으로 바꿀 수 있다(테스트용).

    from runner.gpu_lock import gpu_lock
    with gpu_lock():
        ...  # GPU를 쓰는 일

devlog·studio는 같은 파일을 gpu_lock_wait로 잡는다. 못 잡으면 every초마다 다시 보고 wait초가 지나면 GpuBusy로
포기한다(작업자가 GPU를 쓰는 동안 끝없이 기다리지 않는다). 재진입은 하지 않는다.
"""

import fcntl
import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

log = logging.getLogger("runner")

LOCK_ENV = "CUTPICK_GPU_LOCK"
DEFAULT_PATH = "/tmp/cutpick-gpu.lock"
GPU_WAIT, GPU_EVERY = 30 * 60, 5.0  # gpu_lock_wait: 작업자가 GPU를 쓰는 동안 최대 30분, 5초마다 다시 본다

_held = threading.local()  # 이 스레드가 잡고 있는 잠금 경로(held: set)


def lock_path() -> str:
    return os.environ.get(LOCK_ENV) or DEFAULT_PATH


@contextmanager
def gpu_lock(path: str | None = None) -> Iterator[None]:
    """GPU 잠금을 잡고 with 블록이 끝나면 놓는다. 다른 프로세스가 잡고 있으면 기다린다."""
    path = path or lock_path()
    held = _held.__dict__.setdefault("held", set())
    if path in held:  # 이 스레드가 이미 잡았다. 파일을 새로 열어 또 잡으면 제 잠금을 기다리며 멈추니 그냥 지나간다
        yield
        return
    # 읽기로 열어도 flock은 된다. 다른 사용자가 만든 파일이어도 열 수 있게 쓰기 권한은 요구하지 않는다
    fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o666)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log.info("GPU 잠금을 다른 프로세스가 쓰고 있다. 놓을 때까지 기다린다: %s", path)
            fcntl.flock(fd, fcntl.LOCK_EX)
        held.add(path)
        try:
            yield
        finally:
            held.discard(path)
    finally:
        os.close(fd)  # 닫으면 잠금도 풀린다


class GpuBusy(RuntimeError):
    pass


@contextmanager
def gpu_lock_wait(wait: float = GPU_WAIT, every: float = GPU_EVERY, sleep=time.sleep,
                  clock=time.monotonic) -> Iterator[dict]:
    """GPU 잠금을 잡고 with 블록이 끝나면 놓는다. wait초 안에 못 잡으면 GpuBusy. {"waited": 초}를 준다."""
    path = lock_path()
    start = clock()
    with open(path, "a") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if clock() - start >= wait:
                    raise GpuBusy(f"GPU 잠금({path})을 {wait:.0f}초 안에 잡지 못했다") from None
                sleep(every)
        try:
            yield {"waited": round(clock() - start, 1)}
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
