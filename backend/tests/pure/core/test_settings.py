"""전역 설정 테스트."""

import pytest
from pydantic import SecretStr, ValidationError

from core.matrix.grid_keymaker_secret_manager import Settings


def test_cors_origins_come_from_frontend_base_url():
    settings = Settings(frontend_base_url=" https://app.example.com/ , http://localhost:3000,")
    assert settings.cors_origins == ["https://app.example.com", "http://localhost:3000"]


def test_allowed_emails_ignore_case_spaces_and_blanks():
    settings = Settings(allowed_emails=" A@Example.com , b@example.com,,")
    assert settings.allowed_email_set == {"a@example.com", "b@example.com"}
    assert Settings(_env_file=None).allowed_email_set == frozenset()  # 기본은 제한 없음


def test_admin_emails_ignore_case_and_default_to_nobody():
    settings = Settings(admin_emails=" Admin@Example.com ,,")
    assert settings.admin_email_set == {"admin@example.com"}
    assert Settings(_env_file=None).admin_email_set == frozenset()  # 비우면 아무도 관리자가 아니다


def test_secrets_are_hidden():
    settings = Settings(worker_token="t" * 32, r2_secret_access_key="r2-secret")
    assert isinstance(settings.worker_token, SecretStr)
    assert settings.worker_token.get_secret_value() == "t" * 32
    assert settings.r2_secret_access_key.get_secret_value() == "r2-secret"
    assert "r2-secret" not in repr(settings) and "t" * 32 not in repr(settings)


def test_http_defaults():
    settings = Settings(_env_file=None)
    assert settings.expose_docs is False  # 운영이 기본. 개발은 .env.example·scripts/dev.sh가 켠다
    assert settings.upload_presign_expires_seconds == 1800
    assert settings.presign_expires_seconds == 3600
    assert settings.cors_origin_regex == ""
    assert settings.max_request_bytes == 1_048_576
    assert settings.max_internal_request_bytes == 16_777_216
    assert settings.worker_token.get_secret_value() == ""


def test_database_password_not_in_repr():
    settings = Settings(database_url="postgresql+psycopg://app:pw-secret@db/app")
    assert "pw-secret" not in repr(settings)
    assert settings.database_url.endswith("@db/app")


@pytest.mark.parametrize("value", ["*", "https://app.example.com,*", "https://*.example.com"])
def test_frontend_base_url_rejects_wildcard(value):
    """CORS 허용 출처에 *를 쓰면 모든 출처가 열린다. 프리뷰 출처는 cors_origin_regex로 적는다(G-11)."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, frontend_base_url=value)


def test_google_app_client_ids_are_a_comma_list():
    settings = Settings(google_app_client_ids=" web.apps.googleusercontent.com , ios.apps.googleusercontent.com,")
    assert settings.google_app_client_id_list == ["web.apps.googleusercontent.com", "ios.apps.googleusercontent.com"]
    assert Settings(_env_file=None).google_app_client_id_list == []
    assert Settings(_env_file=None).kakao_app_id == ""


def test_llm_monthly_budget_blank_is_none(monkeypatch):
    """.env.example처럼 빈 값(LLM_MONTHLY_BUDGET_USD=)이어도 서버가 뜬다."""
    monkeypatch.setenv("LLM_MONTHLY_BUDGET_USD", "")
    assert Settings(_env_file=None).llm_monthly_budget_usd is None
    assert Settings(llm_monthly_budget_usd="12.5").llm_monthly_budget_usd == 12.5
    with pytest.raises(ValidationError):
        Settings(llm_monthly_budget_usd=0)
