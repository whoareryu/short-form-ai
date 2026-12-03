"""전역 설정·비밀값 매니저. .env를 읽는 유일한 지점이며 다른 코드는 os.environ을 직접 읽지 않는다."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )

    app_name: str = "app"
    database_url: str
    frontend_base_url: str = "http://localhost:3000"
    r2_endpoint_url: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    worker_token: str = ""
    max_upload_bytes: int = 2 * 1024**3
    presign_expires_seconds: int = 3600
    job_lease_seconds: int = 1800
    job_max_attempts: int = 3


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
