"""나눠 올리기(S3 멀티파트 업로드) 저장소 포트."""

from abc import ABC, abstractmethod


class MultipartUploadStorage(ABC):
    @abstractmethod
    def start_multipart(self, key: str, *, content_type: str) -> str:
        """업로드 ID를 돌려준다."""

    @abstractmethod
    def presign_upload_part(self, key: str, upload_id: str, part_number: int, *, content_length: int,
                            expires_seconds: int) -> str:
        """파트 하나의 presigned PUT URL. content_length를 서명에 묶는다."""

    @abstractmethod
    def complete_multipart(self, key: str, upload_id: str, parts: list[tuple[int, str]]) -> None:
        """(파트 번호, ETag) 목록으로 파트를 합친다.

        업로드 ID가 없으면(이미 합쳤거나 취소했다) 아무것도 하지 않는다. 결과는 head로 확인한다.
        파트가 맞지 않으면 InvalidUpload, 저장소에 접근할 수 없으면 StorageUnavailable.
        """

    @abstractmethod
    def abort_multipart(self, key: str, upload_id: str) -> None:
        """올린 파트를 버린다. 업로드 ID가 없으면 아무것도 하지 않는다."""
