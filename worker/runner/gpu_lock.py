"""GPU 잠금: 작업자와 devlog 사진 생성이 GPU를 동시에 쓰지 않게 한다(docs/design/worker-runner.md 3장).

잠금 파일에 fcntl.flock 배타 잠금을 건다. 다른 쪽이 잡고 있으면 놓을 때까지 기다린다.
프로세스가 죽으면 커널이 잠금을 풀어 준다. 경로는 CUTPICK_GPU_LOCK으로 바꿀 수 있다(테스트용).

    from runner.gpu_lock import gpu_lock
    with gpu_lock():
        ...  # GPU를 쓰는 일
"""

import fcntl
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager

log = logging.getLogger("runner")

LOCK_ENV = "CUTPICK_GPU_LOCK"
DEFAULT_PATH = "/tmp/cutpick-gpu.lock"


def lock_path() -> str:
    return os.environ.get(LOCK_ENV) or DEFAULT_PATH


@contextmanager
def gpu_lock(path: str | None = None) -> Iterator[None]:
    """GPU 잠금을 잡고 with 블록이 끝나면 놓는다. 다른 프로세스가 잡고 있으면 기다린다."""
    path = path or lock_path()
    # 읽기로 열어도 flock은 된다. 다른 사용자가 만든 파일이어도 열 수 있게 쓰기 권한은 요구하지 않는다
    fd = os.open(path, os.O_RDONLY | os.O_CREAT, 0o666)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log.info("GPU 잠금을 다른 프로세스가 쓰고 있다. 놓을 때까지 기다린다: %s", path)
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)  # 닫으면 잠금도 풀린다
