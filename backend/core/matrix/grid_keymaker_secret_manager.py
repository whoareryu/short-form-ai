"""전역 설정·비밀값 매니저. .env를 읽는 유일한 지점이며 다른 코드는 os.environ을 직접 읽지 않는다."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )

    app_name: str = "app"
    database_url: str = Field(repr=False)  # 비밀번호가 들어 있다
    frontend_base_url: str = "http://localhost:3000"  # 쉼표로 여러 출처를 적을 수 있다
    cors_origin_regex: str = ""  # 예: Vercel 프리뷰 출처
    expose_docs: bool = False  # 켜면 /docs·/redoc·/openapi.json을 연다. 개발에서만 켠다(.env.example, scripts/dev.sh)
    max_request_bytes: int = 1_048_576
    max_internal_request_bytes: int = 16_777_216  # /api/v1/internal/ 경로
    r2_endpoint_url: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_bucket: str = ""
    worker_token: SecretStr = SecretStr("")
    # 30분 1080p(휴대폰 16~20Mbps면 3.6~4.5GB)에 여유. S3·R2 단일 PUT 상한(5GiB)과 같아 작은 파일 경로도 그대로 된다
    max_upload_bytes: int = 5 * 1024**3
    presign_expires_seconds: int = 3600  # 다운로드·작업자 산출물·원본 읽기 URL
    upload_presign_expires_seconds: int = Field(1800, gt=0)  # 사용자 업로드(원본 영상·사진) PUT URL
    job_lease_seconds: int = 1800
    job_max_attempts: int = 3
    job_queue_timeout_seconds: int = Field(7200, gt=0)  # queued로 이만큼 아무도 받지 않으면 실패(worker_unavailable)
    worker_alive_seconds: int = Field(600, gt=0)  # 이 안에 claim이 있었으면(또는 리스가 남은 작업이 있으면) 대기 기한을 적용하지 않는다
    retry_backoff_seconds: int = Field(30, gt=0)  # 재시도 대기 = 이 값 * 시도 횟수
    max_shorts: int = Field(5, gt=0)
    max_short_seconds: float = Field(180, gt=0)
    max_active_projects_per_user: int = Field(3, gt=0)  # 진행 중(작업자가 처리 중인 상태) 프로젝트 상한
    max_daily_projects_per_user: int = Field(10, gt=0)  # 최근 24시간에 만들 수 있는 프로젝트 수
    max_active_projects_total: int = Field(20, gt=0)  # 서비스 전체 진행 중 프로젝트 상한(작업자 한 대)
    # 로그인(구글·카카오 OAuth)과 쿠키 세션
    public_api_base_url: str = "http://localhost:8000"  # OAuth 콜백 주소의 기준
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    kakao_client_id: str = ""  # 카카오 REST API 키
    kakao_client_secret: SecretStr = SecretStr("")
    # 앱 토큰 로그인(POST /api/v1/auth/{provider}/token). 비우면 그 제공자의 앱 로그인은 꺼진다
    google_app_client_ids: str = ""  # 쉼표로 여러 개. 앱이 받은 ID 토큰의 aud(웹·iOS·Android 클라이언트)
    kakao_app_id: str = ""  # 카카오 콘솔의 숫자 앱 ID
    session_cookie_domain: str = ""  # 비우면 API 호스트 전용 쿠키(운영·로컬 모두 비운다)
    session_days: int = Field(30, gt=0)
    # 개발 중 접근 제한. 쉼표로 여러 개, 대소문자·앞뒤 공백 무시. 비우면 제한 없음
    allowed_emails: str = ""
    # 관리자(/api/v1/admin). 쉼표로 여러 개, 대소문자·앞뒤 공백 무시. 비우면 아무도 관리자가 아니다(허용 목록과 반대)
    admin_emails: str = ""
    # devlog 주간 보고 폴더(weekly-*.json). 운영은 읽기 전용 볼륨 /data/devlog-reports. 비우면 관리자 화면에 "연결 안 됨"
    devlog_reports_dir: str = ""
    # 방문 로그(access_logs)·관리자 감사 로그의 ip_hash, 로그인 거절 email_hash의 비밀. 용도별 하위 키로 나눠 쓴다
    # (grid_operator_access_log_manager). 비우면 ip_hash를 남기지 않는다
    access_log_ip_key: SecretStr = SecretStr("")
    # 관리자 슬랙 알림(감지 높음 등급, systemd 타이머가 scripts/send_admin_alerts.py를 부른다). 슬랙 incoming webhook 주소.
    # 비우면 알림이 꺼진다. 실패 알림 CUTPICK_ALERT_URL(alerts.env)과 따로 둔다
    admin_alert_webhook: SecretStr = SecretStr("")
    # 인스타 자동 응답(apps/instagram, /api/instagram/webhook). 켜기와 아래 네 값이 모두 있어야 동작하고, 아니면 404
    ig_autoreply_enabled: bool = False
    ig_webhook_verify_token: SecretStr = SecretStr("")  # 메타 웹훅 등록 때 적는 확인 토큰
    ig_app_secret: SecretStr = SecretStr("")  # X-Hub-Signature-256 검증 키(메타 앱 시크릿)
    ig_user_id: str = ""  # 인스타 계정 숫자 ID(17로 시작). 보내기 주소와 우리 계정 판별에 쓴다
    ig_messaging_token: SecretStr = SecretStr("")  # 메시지 보내기 토큰(게시 토큰과 따로)
    # 관리자 리소스·할당량 화면(/api/v1/admin/resources). 비우면 화면에 null로 나온다
    ig_token_issued: str = ""  # IG_MESSAGING_TOKEN 발급일(YYYY-MM-DD). 교체까지 남은 날을 센다
    llm_monthly_budget_usd: float | None = Field(None, gt=0)  # LLM(claude) 월 예산(USD)

    @field_validator("llm_monthly_budget_usd", mode="before")
    @classmethod
    def _blank_budget_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("frontend_base_url")
    @classmethod
    def _reject_wildcard(cls, value: str) -> str:
        if "*" in value:  # 모든 출처가 열린다. 프리뷰 출처는 cors_origin_regex로 적는다
            raise ValueError("FRONTEND_BASE_URL에는 *를 쓸 수 없다")
        return value

    @property
    def secure_cookies(self) -> bool:
        """API가 https로 열려 있을 때만 Secure 쿠키를 쓴다(로컬 http 개발 허용)."""
        return self.public_api_base_url.startswith("https://")

    @property
    def frontend_url(self) -> str:
        """로그인 뒤 돌아갈 화면 주소. 허용 출처 목록의 첫 번째."""
        return self.cors_origins[0] if self.cors_origins else ""

    @property
    def google_app_client_id_list(self) -> list[str]:
        return [c.strip() for c in self.google_app_client_ids.split(",") if c.strip()]

    @property
    def allowed_email_set(self) -> frozenset[str]:
        """허용 이메일(소문자). 비어 있으면 누구나 로그인할 수 있다."""
        return frozenset(e.strip().lower() for e in self.allowed_emails.split(",") if e.strip())

    @property
    def admin_email_set(self) -> frozenset[str]:
        """관리자 이메일(소문자). 비어 있으면 관리자가 없다."""
        return frozenset(e.strip().lower() for e in self.admin_emails.split(",") if e.strip())

    @property
    def cors_origins(self) -> list[str]:
        """frontend_base_url을 쉼표로 나누고 끝의 /를 뗀 허용 출처 목록."""
        return [o.strip().rstrip("/") for o in self.frontend_base_url.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    # 필수 값은 환경 변수(.env)에서 채워진다. 타입 검사기는 이를 몰라 '인수 없음'으로 오판한다.
    return Settings()  # pyright: ignore[reportCallIssue]
