"""유스케이스 정책 설정."""

from pydantic import BaseModel


class EditingSettings(BaseModel):
    max_upload_bytes: int
    presign_expires_seconds: int
    job_lease_seconds: int
    job_max_attempts: int
    retry_backoff_seconds: int = 30  # 재시도 대기 = 이 값 * 시도 횟수
    max_shorts: int = 20
    max_short_seconds: float = 180
