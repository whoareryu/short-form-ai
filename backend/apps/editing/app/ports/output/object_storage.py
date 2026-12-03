"""객체 저장소 포트."""

from abc import ABC, abstractmethod


class ObjectStorage(ABC):
    @abstractmethod
    def presign_put(self, key: str, *, content_type: str | None, content_length: int | None,
                    expires_seconds: int) -> str:
        """content_type·content_length가 있으면 서명에 묶는다."""

    @abstractmethod
    def presign_get(self, key: str, *, expires_seconds: int, download_filename: str | None = None) -> str:
        """download_filename이 있으면 브라우저가 그 이름으로 내려받게 한다."""

    @abstractmethod
    def head(self, key: str) -> int | None:
        """바이트 크기. 객체가 없으면 None, 저장소에 접근할 수 없으면 StorageUnavailable."""
