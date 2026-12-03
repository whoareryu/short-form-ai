"""전역 설정·비밀값 매니저. .env를 읽는 유일한 지점이며 다른 코드는 os.environ을 직접 읽지 않는다."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )

    app_name: str = "app"
    database_url: str = Field(repr=False)  # 비밀번호가 들어 있다
    frontend_base_url: str = "http://localhost:3000"  # 쉼표로 여러 출처를 적을 수 있다
    cors_origin_regex: str = ""  # 예: Vercel 프리뷰 출처
    expose_docs: bool = True  # 운영에서는 False로 /docs·/openapi.json을 끈다
    max_request_bytes: int = 1_048_576
    max_internal_request_bytes: int = 16_777_216  # /api/v1/internal/ 경로
    r2_endpoint_url: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_bucket: str = ""
    worker_token: SecretStr = SecretStr("")
    max_upload_bytes: int = 2 * 1024**3
    presign_expires_seconds: int = 3600
    job_lease_seconds: int = 1800
    job_max_attempts: int = 3

    @property
    def cors_origins(self) -> list[str]:
        """frontend_base_url을 쉼표로 나누고 끝의 /를 뗀 허용 출처 목록."""
        return [o.strip().rstrip("/") for o in self.frontend_base_url.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
