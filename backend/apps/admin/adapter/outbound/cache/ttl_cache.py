"""짧은 메모리 캐시(stale-while-revalidate). 부르는 쪽을 앞선 측정 뒤에 세워 두지 않는다.

- 값이 ttl_seconds 안이면 그 값을 준다.
- 만료됐으면 지난 값을 바로 주고, 뒤(daemon 스레드)에서 하나만 새로 잰다. 실패하면 지난 값을 두고 다음에 다시 잰다.
- 값이 아직 없으면 부른 쪽이 잰다. 그동안 들어온 요청은 기다리지 않고 "측정 중"(ResourceUnavailable)을 받는다.
- 첫 측정의 오류는 남기지 않고 그대로 올린다(다음에 다시 잰다).
값에는 측정 시각(measured_at)이 들어 있어 지난 값인지 화면이 안다.
"""

import logging
import threading
import time
from collections.abc import Callable
from typing import Generic, TypeVar

from apps.admin.domain.errors import ResourceUnavailable

T = TypeVar("T")
MEASURING = "측정 중: 앞선 측정이 끝나면 나온다. 잠시 뒤 다시 열기"

logger = logging.getLogger(__name__)


def _daemon(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="admin-cache-refresh", daemon=True).start()


class TtlCache(Generic[T]):
    def __init__(self, ttl_seconds: float, now: Callable[[], float] = time.monotonic,
                 spawn: Callable[[Callable[[], None]], None] = _daemon) -> None:
        self._ttl = ttl_seconds
        self._now = now
        self._spawn = spawn
        self._lock = threading.Lock()
        self._value: T | None = None
        self._at = 0.0
        self._loading = False

    def get(self, load: Callable[[], T]) -> T:
        with self._lock:
            if self._value is not None:
                if self._now() - self._at >= self._ttl and not self._loading:
                    self._loading = True
                    self._spawn(lambda: self._refresh(load))
                return self._value
            if self._loading:
                raise ResourceUnavailable(MEASURING)
            self._loading = True
        try:
            value = load()
        except BaseException:
            with self._lock:
                self._loading = False
            raise
        self._store(value)
        return value

    def _refresh(self, load: Callable[[], T]) -> None:
        try:
            value = load()
        except Exception as e:  # noqa: BLE001  지난 값을 두고 다음에 다시 잰다
            logger.warning("캐시 새로 재기 실패(%s)", type(e).__name__)
            with self._lock:
                self._loading = False
            return
        self._store(value)

    def _store(self, value: T) -> None:
        with self._lock:
            self._value, self._at, self._loading = value, self._now(), False
