import json
from datetime import date, timedelta

import pytest

from devlog import tokenage

TODAY = date(2026, 12, 21)


def _issued(days):
    return (TODAY - timedelta(days=days)).isoformat()


@pytest.mark.parametrize(("days", "warns"), [(79, False), (80, True), (81, True)])
def test_warns_from_80_days(days, warns):
    found = tokenage.notice(_issued(days), TODAY)
    assert (found is not None) == warns
    if warns:
        assert found[0] == "old" and "토큰 교체 필요" in found[1] and f"{days}일" in found[1]


def test_unset_and_invalid():
    assert tokenage.notice("", TODAY)[0] == "unset"
    assert tokenage.notice(None, TODAY)[0] == "unset"
    assert tokenage.notice("2026/12/01", TODAY)[0] == "invalid"


class Box:
    def __init__(self):
        self.sent = []

    def __call__(self, title, body):
        self.sent.append(body)


def test_old_token_notifies_once_a_day(tmp_path):
    box = Box()
    assert "토큰 교체 필요" in tokenage.check(tmp_path, TODAY, box, issued=_issued(81))
    assert tokenage.check(tmp_path, TODAY, box, issued=_issued(81)) is None  # 같은 날 다시 돌려도 한 번
    assert tokenage.check(tmp_path, TODAY + timedelta(days=1), box, issued=_issued(81)) is not None
    assert len(box.sent) == 2


def test_unset_notifies_only_once_and_resets_when_fixed(tmp_path):
    box = Box()
    assert "미설정" in tokenage.check(tmp_path, TODAY, box, issued="")
    assert tokenage.check(tmp_path, TODAY + timedelta(days=1), box, issued="") is None
    assert len(box.sent) == 1
    assert tokenage.check(tmp_path, TODAY, box, issued=_issued(10)) is None
    assert not (tmp_path / tokenage.STATE).exists()  # 값을 넣으면 기록을 지운다
    assert tokenage.check(tmp_path, TODAY, box, issued="") is not None  # 다시 비우면 또 한 번


def test_dry_run_returns_text_without_notify_or_state(tmp_path):
    box = Box()
    assert tokenage.check(tmp_path, TODAY, box, dry_run=True, issued=_issued(85)) is not None
    assert box.sent == [] and not (tmp_path / tokenage.STATE).exists()


def test_reads_environment(tmp_path, monkeypatch):
    monkeypatch.setenv(tokenage.KEY, _issued(80))
    box = Box()
    assert tokenage.check(tmp_path, TODAY, box) is not None
    assert json.loads((tmp_path / tokenage.STATE).read_text()) == {"kind": "old", "on": TODAY.isoformat()}
