"""환경 변수가 EditingSettings로 이어지는지 확인한다."""

import pytest
from pydantic import ValidationError

from apps.editing.dependencies import editing_dependencies as deps
from core.matrix.grid_keymaker_secret_manager import Settings


def test_plan_limits_come_from_env(monkeypatch):
    monkeypatch.setenv("RETRY_BACKOFF_SECONDS", "5")
    monkeypatch.setenv("MAX_SHORTS", "3")
    monkeypatch.setenv("MAX_SHORT_SECONDS", "59.5")
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None))
    settings = deps.get_editing_settings()
    assert (settings.retry_backoff_seconds, settings.max_shorts, settings.max_short_seconds) == (5, 3, 59.5)


def test_plan_limit_env_defaults(monkeypatch):
    for name in ("RETRY_BACKOFF_SECONDS", "MAX_SHORTS", "MAX_SHORT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None))
    settings = deps.get_editing_settings()
    assert (settings.retry_backoff_seconds, settings.max_shorts, settings.max_short_seconds) == (30, 5, 180)


@pytest.mark.parametrize("name", ["retry_backoff_seconds", "max_shorts", "max_short_seconds"])
def test_plan_limits_must_be_positive(name):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{name: 0})


def test_upload_limit_default_fits_30_minute_1080p_and_multipart(monkeypatch):
    """30분 1080p(약 4.5GB)가 들어가고, 기본 파트 크기로 나누면 S3·R2 규칙(파트 5MiB 이상, 1만 개 이하)을 지킨다."""
    from apps.editing.domain.value_objects.upload_parts import MAX_PARTS, plan_upload_parts

    monkeypatch.delenv("MAX_UPLOAD_BYTES", raising=False)
    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None))
    settings = deps.get_editing_settings()
    assert settings.max_upload_bytes == 5 * 1024**3
    parts = plan_upload_parts(settings.max_upload_bytes, settings.upload_part_bytes)
    assert settings.upload_part_bytes >= 5 * 1024**2 and len(parts) <= MAX_PARTS
