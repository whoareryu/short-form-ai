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
