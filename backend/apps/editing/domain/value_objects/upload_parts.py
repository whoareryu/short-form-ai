"""나눠 올리기(멀티파트 업로드)의 파트 계획."""

from dataclasses import dataclass

from apps.editing.domain.errors import InvalidUpload

MAX_PARTS = 10_000  # S3·R2 멀티파트 파트 수 상한


@dataclass(frozen=True)
class UploadPart:
    number: int  # 1부터
    size: int


def plan_upload_parts(size_bytes: int, part_bytes: int) -> tuple[UploadPart, ...]:
    """마지막 파트만 작을 수 있다(R2는 마지막을 뺀 파트 크기가 모두 같아야 한다).

    파트 수가 MAX_PARTS를 넘으면 파트를 키운다.
    """
    if size_bytes <= 0 or part_bytes <= 0:
        raise InvalidUpload("파일 크기와 파트 크기는 0보다 커야 한다")
    part = max(part_bytes, -(-size_bytes // MAX_PARTS))
    count = -(-size_bytes // part)
    return tuple(UploadPart(n + 1, min(part, size_bytes - n * part)) for n in range(count))
