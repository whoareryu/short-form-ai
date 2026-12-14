"""GPU 잠금: 다른 프로세스가 잡고 있으면 놓을 때까지 기다리는지 실제 두 프로세스로 확인한다."""

import subprocess
import sys
import time
from pathlib import Path

from runner.gpu_lock import gpu_lock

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
