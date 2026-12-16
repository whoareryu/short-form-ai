"""GPU 잠금: 다른 프로세스가 잡고 있으면 놓을 때까지 기다리는지 실제 두 프로세스로 확인한다.

gpu_lock_wait(devlog·studio가 쓰는, 기한이 지나면 포기하는 잠금)도 여기서 본다."""

import fcntl
import subprocess
import sys
import time
from pathlib import Path

import pytest

from runner.gpu_lock import GpuBusy, gpu_lock, gpu_lock_wait

WORKER = Path(__file__).resolve().parents[1]
HOLD = """
import sys, time
from runner.gpu_lock import gpu_lock
with gpu_lock(sys.argv[1]):
    print("잡음", flush=True)
    time.sleep(float(sys.argv[2]))
"""


def test_waits_while_another_process_holds_the_lock(gpu_lock_path):
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(gpu_lock_path), "0.6"], cwd=WORKER,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout.readline().strip() == "잡음"
        start = time.monotonic()
        with gpu_lock():  # CUTPICK_GPU_LOCK(conftest)이 같은 파일을 가리킨다
            waited = time.monotonic() - start
        assert waited > 0.3
    finally:
        other.wait(5)


def test_lock_is_released_when_holder_is_killed(gpu_lock_path):
    # 기한 초과로 os._exit하거나 죽어도 커널이 잠금을 풀어 다음 쪽이 바로 잡는다
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(gpu_lock_path), "30"], cwd=WORKER,
                             stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline().strip() == "잡음"
    other.kill()
    other.wait(5)
    start = time.monotonic()
    with gpu_lock():
        pass
    assert time.monotonic() - start < 1


def test_wait_lock_takes_free_lock_at_once(gpu_lock_path):
    sleeps = []
    with gpu_lock_wait(wait=0, sleep=sleeps.append, clock=lambda: 0.0) as held:
        assert held == {"waited": 0.0}
    assert sleeps == []


def test_wait_lock_waits_and_reports_wait(gpu_lock_path):
    """다른 프로세스(여기서는 다른 열린 파일)가 잡고 있으면 기다리고, 놓으면 잡은 뒤 기다린 시간을 준다."""
    other = open(gpu_lock_path, "a")
    fcntl.flock(other, fcntl.LOCK_EX)
    now = [0.0]
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        now[0] += s
        if len(sleeps) == 3:
            fcntl.flock(other, fcntl.LOCK_UN)

    with gpu_lock_wait(wait=60, every=5, sleep=sleep, clock=lambda: now[0]) as held:
        assert held["waited"] == 15.0
    assert sleeps == [5, 5, 5]
    other.close()


def test_wait_lock_gives_up_after_limit(gpu_lock_path):
    other = open(gpu_lock_path, "a")
    fcntl.flock(other, fcntl.LOCK_EX)
    now = [0.0]

    def sleep(s):
        now[0] += s

    with pytest.raises(GpuBusy):
        with gpu_lock_wait(wait=20, every=5, sleep=sleep, clock=lambda: now[0]):
            pass
    other.close()


def test_wait_lock_is_released_after_block(gpu_lock_path):
    with gpu_lock_wait(wait=1, every=0.1):
        pass
    with open(gpu_lock_path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # 놓였으면 바로 잡힌다


def test_wait_lock_gives_up_while_worker_holds_the_lock(gpu_lock_path):
    # 작업자(무한 대기 gpu_lock)가 같은 파일을 잡고 있으면 짧게 반복해 기다리다 포기한다
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(gpu_lock_path), "30"], cwd=WORKER,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout.readline().strip() == "잡음"
        waits = []
        with pytest.raises(GpuBusy):
            with gpu_lock_wait(wait=0.3, every=0.05, sleep=lambda s: (waits.append(s), time.sleep(s))):
                pass
        assert len(waits) >= 2
    finally:
        other.kill()
        other.wait(5)


TRY = """
import sys
from runner.gpu_lock import gpu_lock
print("시도", flush=True)
with gpu_lock(sys.argv[1]):
    print("잡음", flush=True)
"""


def test_worker_waits_while_wait_lock_is_held(gpu_lock_path):
    # devlog·studio가 gpu_lock_wait로 잡고 있으면 작업자는 놓을 때까지 기다리고, 놓은 뒤 잡는다
    other = None
    try:
        with gpu_lock_wait(wait=0):
            other = subprocess.Popen([sys.executable, "-c", TRY, str(gpu_lock_path)], cwd=WORKER,
                                     stdout=subprocess.PIPE, text=True)
            assert other.stdout.readline().strip() == "시도"
            time.sleep(0.3)
            assert other.poll() is None  # 잠금을 잡지 못해 기다리고 있다
        assert other.stdout.readline().strip() == "잡음"
        assert other.wait(5) == 0
    finally:
        if other and other.poll() is None:
            other.kill()
            other.wait(5)
