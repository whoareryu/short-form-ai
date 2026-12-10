from datetime import date

from devlog import daily

DAY = date(2026, 12, 11)


def _no(base):
    pass


def test_daily_skips_everything_when_already_published(tmp_path):
    out = tmp_path / DAY.isoformat()
    out.mkdir()
    (out / "published.json").write_text("{}")
    calls = []
    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"), post=lambda o: calls.append("post"), collect=_no) == 0
    assert calls == []


def test_daily_without_commits_does_not_post(tmp_path):
    calls = []

    def make(d, o):
        raise SystemExit(f"{d} 커밋이 없어 만들지 않는다")

    assert daily.run(DAY, tmp_path, make=make, post=lambda o: calls.append("post"), collect=_no) == 0
    assert calls == []


def test_daily_makes_then_posts(tmp_path):
    calls = []
    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append(("make", d, o.name)),
                     post=lambda o: calls.append(("post", o.name)) or "M1", collect=_no) == 0
    assert calls == [("make", DAY, "2026-12-11"), ("post", "2026-12-11")]


def test_daily_post_failure_returns_error(tmp_path):
    def post(o):
        raise daily.PublishError("게시 실패")

    assert daily.run(DAY, tmp_path, make=lambda d, o: None, post=post, collect=_no) == 1


def test_daily_collect_runs_before_make(tmp_path):
    calls = []
    daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"), post=lambda o: "M1",
              collect=lambda b: calls.append(("collect", b)))
    assert calls == [("collect", tmp_path), "make"]


def test_daily_collect_failure_still_posts(tmp_path, capsys):
    calls = []

    def collect(base):
        raise RuntimeError("권한 없음")

    assert daily.run(DAY, tmp_path, make=lambda d, o: calls.append("make"),
                     post=lambda o: calls.append("post") or "M1", collect=collect) == 0
    assert calls == ["make", "post"]
    assert "인사이트 건너뜀: 권한 없음" in capsys.readouterr().err
