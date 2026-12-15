"""관리자가 허용 목록 밖이면 시작할 때 경고만 남긴다."""

import logging

from core.matrix.grid_keymaker_secret_manager import Settings
from core.matrix.grid_zion_session_manager import warn_admins_outside_allowlist


def test_warns_when_admin_outside_allowlist(caplog):
    with caplog.at_level(logging.WARNING):
        warn_admins_outside_allowlist(Settings(allowed_emails="a@example.com", admin_emails="A@example.com,b@example.com"))
    assert "1개" in caplog.text and "b@example.com" not in caplog.text  # 이메일은 로그에 남기지 않는다


def test_no_warning_without_allowlist_or_when_inside(caplog):
    with caplog.at_level(logging.WARNING):
        warn_admins_outside_allowlist(Settings(allowed_emails="", admin_emails="b@example.com"))
        warn_admins_outside_allowlist(Settings(allowed_emails="a@example.com", admin_emails="a@example.com"))
    assert caplog.text == ""
