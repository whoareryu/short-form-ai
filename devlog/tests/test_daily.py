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
    monkeypatch.setattr(daily, "check_token", lambda cfg, client: None)  # 실제 그래프 API를 부르지 않는다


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


def _patch_token(monkeypatch, check):
    import contextlib
    from devlog import hashtags, report
    monkeypatch.setattr(daily, "load_config", lambda: object())
    monkeypatch.setattr(daily.httpx, "Client", lambda **kw: contextlib.nullcontext(object()))
    monkeypatch.setattr(daily, "check_token", check)
    calls = []
    monkeypatch.setattr(hashtags, "collect", lambda b, f, n: calls.append("collect"))
    monkeypatch.setattr(report, "collect_beforeafter", lambda b, f, n: None)
    monkeypatch.setattr(hashtags, "rotate", lambda b, d: None)
    return calls


def test_collect_notifies_when_token_check_fails_and_keeps_collecting(tmp_path, monkeypatch, capsys):
    def check(cfg, client):
        raise daily.PublishError("토큰 확인 실패(400) Session has expired")

    calls = _patch_token(monkeypatch, check)
    sent = []
    daily._collect(tmp_path, notify=lambda title, body: sent.append((title, body)))
    assert calls == ["collect"]  # 인사이트 모으기는 계속한다
    assert len(sent) == 1 and "토큰" in sent[0][0] and "Session has expired" in sent[0][1]
    assert "경고: 인스타그램 토큰 확인 실패" in capsys.readouterr().err


def test_collect_does_not_notify_when_token_is_valid(tmp_path, monkeypatch):
    calls = _patch_token(monkeypatch, lambda cfg, client: None)
    sent = []
    daily._collect(tmp_path, notify=lambda title, body: sent.append(title))
    assert sent == [] and calls == ["collect"]


def test_notify_skips_quietly_without_script(tmp_path, monkeypatch):
    monkeypatch.setattr(daily, "NOTIFY", tmp_path / "없음.sh")
    monkeypatch.setattr(daily.subprocess, "run", lambda *a, **kw: pytest.fail("부르면 안 된다"))
    daily._notify("제목", "내용")


def test_notify_runs_script_with_title_and_body(tmp_path, monkeypatch):
    script = tmp_path / "notify.sh"
    script.write_text("#!/bin/sh\n")
    monkeypatch.setattr(daily, "NOTIFY", script)
    seen = []
    monkeypatch.setattr(daily.subprocess, "run", lambda cmd, **kw: seen.append(cmd))
    daily._notify("제목", "내용")
    assert seen == [[str(script), "제목", "내용"]]


def test_collect_skips_removed_and_does_not_mark_gone(monkeypatch, tmp_path, capsys):
    removed = _posted(tmp_path, "2026-11-01", "A", "REMOVED")
    rec = json.loads((removed / "published.json").read_text())
    (removed / "published.json").write_text(json.dumps({**rec, "removed_at": "2026-11-05T00:00:00+00:00"}))
    gone = _posted(tmp_path, "2026-11-02", "B", "GONE")
    (tmp_path / "posts.json").write_text(json.dumps([{"date": "2026-11-02", "kind": "devlog", "media_id": "GONE"}]))
    before = (gone / "published.json").read_text(), (tmp_path / "posts.json").read_text()
    asked = []

    def fetch(media_id):
        asked.append(media_id)
        raise daily.MediaGone("인사이트 불러오기 실패(400) code=100 ... does not exist")

    _patch_cfg(monkeypatch, fetch)
    daily._collect(tmp_path)
    assert asked == ["GONE"]  # 내림 표시가 있는 게시물은 부르지 않는다
    # 권한 부족일 때도 같은 오류라 목록과 대조할 수 없는 여기서는 영구 기록을 남기지 않는다
    assert ((gone / "published.json").read_text(), (tmp_path / "posts.json").read_text()) == before
    err = capsys.readouterr().err
    assert err.count("인사이트 건너뜀(GONE)") == 1 and "오늘만 건너뜀" in err
