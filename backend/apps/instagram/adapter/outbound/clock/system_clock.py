"""시스템 시계 구현."""

from datetime import UTC, datetime

from apps.instagram.app.ports.output.clock import Clock


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(UTC)
