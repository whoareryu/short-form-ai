import json
from datetime import datetime, timezone

from devlog import report

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def _ba(base, name, media_id=None, at=None, ins=None):
    d = base / "beforeafter" / name
    d.mkdir(parents=True, exist_ok=True)
    if media_id:
        (d / "published.json").write_text(json.dumps({"media_id": media_id, "at": at, "date": name}))
    if ins is not None:
        (d / "insights.json").write_text(json.dumps(ins))
    return d


def _dev(base, name, ins):
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "insights.json").write_text(json.dumps(ins))


def test_collect_beforeafter_after_three_days(tmp_path):
    _ba(tmp_path, "2026-12-18", "m2", "2026-12-18T12:00:00+00:00")
    _ba(tmp_path, "2026-12-16", "m4", "2026-12-16T12:00:00+00:00")
    _ba(tmp_path, "2026-12-15", "m5", "2026-12-15T12:00:00+00:00")
    got = report.collect_beforeafter(
        tmp_path, lambda m: {"views": 7} if m == "m4" else {"reach": 1}, NOW)
    assert got == 1
    assert json.loads((tmp_path / "beforeafter/2026-12-16/insights.json").read_text()) == {"views": 7}
    assert not (tmp_path / "beforeafter/2026-12-18/insights.json").exists()
    assert not (tmp_path / "beforeafter/2026-12-15/insights.json").exists()


def test_rows_split_by_kind(tmp_path):
    _dev(tmp_path, "2026-12-01", {"views": 10})
    _dev(tmp_path, "2026-12-02", {"views": 20, "reels_skip_rate": 40.0, "ig_reels_avg_watch_time": 3000})
    _ba(tmp_path, "2026-12-03", ins={"views": 30})
    rows = report.rows(tmp_path)
    assert [(r["kind"], r["date"], r["views"]) for r in rows] == [
        ("devlog", "2026-12-01", 10), ("devlog", "2026-12-02", 20), ("beforeafter", "2026-12-03", 30)]
    assert rows[1]["skip_rate"] == 40.0 and rows[1]["watch_ms"] == 3000
    assert rows[0]["skip_rate"] is None


def _rows(kind, views):
    return [{"date": f"2026-12-{i + 1:02d}", "kind": kind, "views": v, "skip_rate": None, "watch_ms": None}
            for i, v in enumerate(views)]


def test_summary_recent_average_and_goal():
    s = report.summary(_rows("beforeafter", [100, 500, 3000]))["beforeafter"]
    assert s["recent_avg"] == 1200.0 and s["goal_pct"] == 60 and s["over_goal"] == 1
    assert s["best"] == {"date": "2026-12-03", "views": 3000} and s["count"] == 3
    s8 = report.summary(_rows("beforeafter", [9000, 1, 1, 1, 1, 1, 1, 1]))["beforeafter"]
    assert s8["recent_avg"] == 1.0 and s8["count"] == 8 and s8["over_goal"] == 1


def test_summary_missing_optional_metrics():
    s = report.summary(_rows("devlog", [10]))["devlog"]
    assert s["skip_rate"] is None and s["watch_s"] is None
    rows = _rows("devlog", [10, 20])
    rows[0].update(skip_rate=30.0, watch_ms=2000)
    rows[1].update(skip_rate=50.0, watch_ms=3000)
    s = report.summary(rows)["devlog"]
    assert s["skip_rate"] == 40.0 and s["watch_s"] == 2.5


def test_render_mentions_goal():
    summary = report.summary(_rows("devlog", [1000]) + _rows("beforeafter", [500]))
    text = report.render(summary)
    assert "전후 비교" in text and "개발 일지" in text and "2000" in text
    assert "50%" in text and "25%" in text
    assert "아직 모인 인사이트가 없다" in report.render(report.summary([]))
