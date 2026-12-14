import json
from datetime import datetime, timedelta, timezone
from datetime import date

import pytest

from devlog import daily

DAY = date(2026, 12, 11)


def _no(base):
    pass


@pytest.fixture(autouse=True)
def _no_capture(monkeypatch):
    monkeypatch.setattr(daily, "_shoot", lambda day: None)  # 실제 화면 빌드·캡처를 돌리지 않는다


def test_daily_skips_everything_when_already_published(tmp_path):
    out = tmp_path / DAY.isoformat()
    out.mkdir()
    (out / "published.json").write_text("{}")
    calls = []
    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"), collect=_no) == 0
    assert calls == []


def test_daily_without_commits_does_not_post(tmp_path):
    calls = []

    def make(d, o):
        raise SystemExit(f"{d} 커밋이 없어 만들지 않는다")

    assert daily.run(DAY, tmp_path, make=make, collect=_no) == 0
    assert calls == []


def test_daily_makes_without_posting(tmp_path):
    calls = []
    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append(("make", d, o.name)), collect=_no) == 0
    assert calls == [("make", DAY, "2026-12-11")]


def test_daily_collect_runs_before_make(tmp_path):
    calls = []
    daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"),
              collect=lambda b: calls.append(("collect", b)))
    assert calls == [("collect", tmp_path), "make"]


def test_daily_collect_failure_still_makes(tmp_path, capsys):
    calls = []

    def collect(base):
        raise RuntimeError("권한 없음")

    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"), collect=collect) == 0
    assert calls == ["make"]
    assert "인사이트 건너뜀: 권한 없음" in capsys.readouterr().err


def test_daily_shoots_before_make_and_survives_capture_failure(tmp_path, capsys):
    calls = []

    def shoot(day):
        calls.append(("shoot", day))
        raise RuntimeError("화면 서버가 뜨지 않았다")

    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"), collect=_no, shoot=shoot) == 0
    assert calls == [("shoot", DAY), "make"]
    assert "화면 캡처 건너뜀: 화면 서버가 뜨지 않았다" in capsys.readouterr().err


def test_daily_does_not_shoot_published_day(tmp_path):
    out = tmp_path / DAY.isoformat()
    out.mkdir()
    (out / "published.json").write_text("{}")
    calls = []
    daily.run(DAY, tmp_path, make=lambda d, o: None, collect=_no, shoot=calls.append)
    assert calls == []


def _posted(base, name, set_id, media_id, views=None, age=timedelta(days=4)):
    d = base / name
    d.mkdir()
    (d / "hashtags.json").write_text(json.dumps({"set": set_id, "tags": ""}))
    at = (datetime.now(timezone.utc) - age).isoformat()
    (d / "published.json").write_text(json.dumps({"media_id": media_id, "at": at}))
    if views is not None:
        (d / "insights.json").write_text(json.dumps({"views": views, "reach": 1}))
    return d


def _patch_cfg(monkeypatch, fetch):
    monkeypatch.setattr(daily, "load_config", lambda: object())
    monkeypatch.setattr(daily, "fetch_insights", lambda cfg, client, media_id: fetch(media_id))


def test_collect_saves_insights_and_rotates(monkeypatch, tmp_path, capsys):
    # A 100x3, B 90x3 있고 C는 2번 + 3일 지난 새 날(views 10)로 3번째가 채워져 꼴찌 교체
    for i, (s, v) in enumerate([("A", 100)] * 3 + [("B", 90)] * 3 + [("C", 70)] * 2):
        _posted(tmp_path, f"2026-11-{i + 1:02d}", s, f"M{i}", views=v)
    new = _posted(tmp_path, "2026-11-20", "C", "MN")
    _patch_cfg(monkeypatch, lambda media_id: {"views": 10, "reach": 5})
    daily._collect(tmp_path)
    assert json.loads((new / "insights.json").read_text()) == {"views": 10, "reach": 5}
    assert "해시태그 묶음 C 빼고 D 넣음" in capsys.readouterr().out
    assert json.loads((tmp_path / "hashtag-sets.json").read_text())["active"] == ["A", "B", "D"]


def test_collect_one_failed_post_does_not_stop_others(monkeypatch, tmp_path, capsys):
    bad = _posted(tmp_path, "2026-11-01", "A", "BAD")
    good = _posted(tmp_path, "2026-11-02", "B", "GOOD")

    def fetch(media_id):
        if media_id == "BAD":
            raise daily.PublishError("삭제된 게시물(400)")
        return {"views": 7, "reach": 3}

    _patch_cfg(monkeypatch, fetch)
    daily._collect(tmp_path)
    assert not (bad / "insights.json").exists() and (good / "insights.json").exists()
    assert "인사이트 건너뜀(BAD): 삭제된 게시물(400)" in capsys.readouterr().err


def test_daily_collect_includes_beforeafter(tmp_path, monkeypatch):
    import contextlib
    from devlog import hashtags, report
    calls = []
    monkeypatch.setattr(daily, "load_config", lambda: object())
    monkeypatch.setattr(daily.httpx, "Client", lambda **kw: contextlib.nullcontext(object()))
    monkeypatch.setattr(daily, "fetch_insights", lambda cfg, client, mid: {"views": 1})
    monkeypatch.setattr(hashtags, "collect", lambda b, f, n: calls.append(("devlog", f("m"))))
    monkeypatch.setattr(report, "collect_beforeafter", lambda b, f, n: calls.append(("beforeafter", f("m"))))
    monkeypatch.setattr(hashtags, "rotate", lambda b, d: None)
    daily._collect(tmp_path)
    assert calls == [("devlog", {"views": 1}), ("beforeafter", {"views": 1})]
