"""이 백엔드가 도는 기계의 CPU·메모리·디스크·가동 시간(psutil).

운영 백엔드는 docker 컨테이너다. 컨테이너의 /proc는 메모리·CPU·부팅 시각을 따로 나누지 않아(cgroup 한도 없음)
값은 WSL VM 전체다. 디스크는 컨테이너에 보이는 마운트 기준이다:
- root(/): docker 데이터 영역. Postgres 볼륨(pgdata)·이미지와 같은 WSL 디스크
- backups: 마이그레이션 직전 DB 백업(/home/whoareryu/Backups/cutpick-db/pre-migrate)
미디어는 R2에 있어 디스크에 없다. 없는 경로는 뺀다(로컬 실행).
"""

import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import psutil

from apps.admin.app.dtos.resource_dtos import ByteUsage, DiskUsage, ServerResources
from apps.admin.app.ports.output.server_probe import ServerProbe

DISKS = (("root", "/"), ("backups", "/backups/pre-migrate"))
CPU_INTERVAL = 0.2  # CPU 사용률을 재는 시간(초)
CONTAINER_NOTE = ("컨테이너 안에서 읽은 값이다. CPU·메모리·가동 시간은 WSL VM 전체(컨테이너 한도 없음), "
                  "디스크는 컨테이너에 붙은 마운트 기준이다")
HOST_NOTE = "컨테이너 밖에서 읽은 값이다(로컬 실행)"


def _in_docker() -> bool:
    return Path("/.dockerenv").exists()


def _bytes(used: int, total: int) -> ByteUsage:
    return ByteUsage(used_bytes=used, total_bytes=total, percent=round(used / total * 100, 1) if total else 0.0)


class PsutilServerProbe(ServerProbe):
    def __init__(self, disks: tuple[tuple[str, str], ...] = DISKS, in_container: Callable[[], bool] = _in_docker,
                 cpu_interval: float = CPU_INTERVAL) -> None:
        self._disks = disks
        self._in_container = in_container
        self._cpu_interval = cpu_interval

    def snapshot(self) -> ServerResources:
        container = self._in_container()
        mem = psutil.virtual_memory()
        boot = datetime.fromtimestamp(psutil.boot_time(), UTC)
        disks = []
        for label, path in self._disks:
            if os.path.exists(path):
                d = psutil.disk_usage(path)
                disks.append(DiskUsage(label=label, path=path, usage=_bytes(d.used, d.total)))
        return ServerResources(
            scope="container" if container else "host", scope_note=CONTAINER_NOTE if container else HOST_NOTE,
            cpu_percent=psutil.cpu_percent(interval=self._cpu_interval), cpu_cores=psutil.cpu_count() or 1,
            load_avg_1m=round(os.getloadavg()[0], 2) if hasattr(os, "getloadavg") else None,
            memory=_bytes(mem.total - mem.available, mem.total), disks=disks,
            boot_time=boot, uptime_seconds=int((datetime.now(UTC) - boot).total_seconds()),
        )
