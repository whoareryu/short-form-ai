"""python -m runner: worker/.env를 읽고 작업자를 돌린다. Ctrl-C·SIGTERM이면 처리 중인 작업을 끝내고 멈춘다."""

import logging
import os
import signal
import sys
import time

from runner.client import JobsClient
from runner.config import ConfigError, from_env, load_env_file, require_gpu
from runner.handlers import HANDLERS
from runner.loop import Unauthorized, Worker
from stt.faster import cuda_device_count


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 5초마다 도는 claim 요청을 줄마다 남기지 않는다
    load_env_file()
    try:
        config = from_env()
        require_gpu(cuda_device_count)
    except ConfigError as e:
        logging.error("%s", e)
        return 2
    # 계약 1장: 프로세스마다 다른 id(재시작한 프로세스의 늦은 요청과 구분한다)
    worker_id = f"{config.worker_name}-{os.getpid()}-{int(time.time())}"
    client = JobsClient(config.api_base, config.worker_token, worker_id)
    worker = Worker(client, HANDLERS, kinds=list(config.kinds) if config.kinds else None,
                    poll_seconds=config.poll_seconds, heartbeat_seconds=config.heartbeat_seconds)

    def on_signal(signum, _frame):
        logging.info("종료 신호(%s): 처리 중인 작업을 끝내고 멈춘다", signal.Signals(signum).name)
        worker.stop()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    try:
        worker.run()
    except Unauthorized as e:
        logging.error("%s", e)
        return 3
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
