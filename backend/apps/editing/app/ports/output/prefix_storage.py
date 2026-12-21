"""객체 저장소의 접두어 단위 포트. 프로젝트를 지울 때 projects/{id}/ 아래를 통째로 세고 지운다."""

from abc import ABC, abstractmethod


class PrefixStorage(ABC):
    @abstractmethod
    def count(self, prefix: str) -> int: ...

    @abstractmethod
    def delete(self, prefix: str) -> int:
        """지운 객체 수. 저장소를 쓸 수 없으면 StorageUnavailable."""
