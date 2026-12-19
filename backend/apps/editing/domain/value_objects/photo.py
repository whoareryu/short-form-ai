"""사진 홍보 영상·여행일지·브이로그의 입력(사진, 클립) 값 객체."""

from dataclasses import dataclass

PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
CLIP_TYPES = {"video/mp4": "mp4", "video/quicktime": "mov"}  # 여행일지 영상·브이로그 클립


@dataclass(frozen=True)
class Photo:
    name: str  # inputs/{n}.{ext}
    content_type: str
    size_bytes: int

    @property
    def is_clip(self) -> bool:
        return self.content_type in CLIP_TYPES
