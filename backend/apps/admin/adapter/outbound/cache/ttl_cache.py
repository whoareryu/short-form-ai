"""짧은 메모리 캐시. 성공한 값만 ttl_seconds 동안 둔다(오류는 두지 않아 다음에 다시 잰다).

재는 동안 잠금을 잡아, 같이 들어온 요청은 앞의 측정을 기다려 그 값을 쓴다(무거운 목록을 겹쳐 돌리지 않는다).
"""

import threading
import time
from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class TtlCache(Generic[T]):
    def __init__(self, ttl_seconds: float, now: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._now = now
        self._lock = threading.Lock()
        self._value: T | None = None
        self._at = 0.0

    def get(self, load: Callable[[], T]) -> T:
        with self._lock:
            if self._value is not None and self._now() - self._at < self._ttl:
                return self._value
            value = load()
            self._value, self._at = value, self._now()
            return value
