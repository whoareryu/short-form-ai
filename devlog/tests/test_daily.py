from datetime import date

from devlog import daily

DAY = date(2026, 12, 11)


def test_daily_skips_everything_when_already_published(tmp_path):
    out = tmp_path / DAY.isoformat()
    out.mkdir()
    (out / "published.json").write_text("{}")
    calls = []
    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"), post=lambda o: calls.append("post")) == 0
    assert calls == []


def test_daily_without_commits_does_not_post(tmp_path):
    calls = []

    def make(d, o):
        raise SystemExit(f"{d} 커밋이 없어 만들지 않는다")

    assert daily.run(DAY, tmp_path, make=make, post=lambda o: calls.append("post")) == 0
    assert calls == []


def test_daily_makes_then_posts(tmp_path):
    calls = []
    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append(("make", d, o.name)),
                     post=lambda o: calls.append(("post", o.name)) or "M1") == 0
    assert calls == [("make", DAY, "2026-12-11"), ("post", "2026-12-11")]


def test_daily_post_failure_returns_error(tmp_path):
    def post(o):
        raise daily.PublishError("게시 실패")

    assert daily.run(DAY, tmp_path, make=lambda d, o: None, post=post) == 1
