"""유스케이스 정책 설정."""

from pydantic import BaseModel


class EditingSettings(BaseModel):
    max_upload_bytes: int
    presign_expires_seconds: int
    job_lease_seconds: int
    job_max_attempts: int
