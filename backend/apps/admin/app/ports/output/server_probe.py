"""이 백엔드가 도는 기계의 CPU·메모리·디스크를 읽는 포트."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.resource_dtos import ServerResources


class ServerProbe(ABC):
    @abstractmethod
    def snapshot(self) -> ServerResources: ...
