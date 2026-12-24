"""객체 저장소(R2) 사용량 포트."""

from abc import ABC, abstractmethod

from apps.admin.app.dtos.resource_dtos import StorageUsage


class StorageUsageReader(ABC):
    @abstractmethod
    def usage(self) -> StorageUsage:
        """설정이 없거나 거절되면 ResourceUnavailable."""
