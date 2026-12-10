"""사진 홍보 영상의 입력 사진 값 객체."""

from dataclasses import dataclass

PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


@dataclass(frozen=True)
class Photo:
    name: str  # inputs/{n}.{ext}
    content_type: str
    size_bytes: int
