import json
from datetime import date, datetime, timezone

from devlog import hashtags

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def day(base, name, set_id=None, media_id=None, at=None, views=None, manual=False):
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    if set_id:
        (d / "hashtags.json").write_text(json.dumps({"set": set_id, "tags": hashtags.tag_line(set_id)}))
    if media_id:
        pub = {"date": name, "how": "api", "media_id": media_id, "at": at or "2026-12-11T14:55:00+00:00"}
        (d / "published.json").write_text(json.dumps(pub))
    elif manual:
        (d / "published.json").write_text(json.dumps({"date": name, "how": "manual", "note": "x"}))
    if views is not None:
        (d / "insights.json").write_text(json.dumps({"views": views, "reach": 1}))
    return d


def test_choose_least_used_then_order(tmp_path):
    day(tmp_path, "2026-12-01", "A", "m1")
    day(tmp_path, "2026-12-02", "B", "m2")
    today = tmp_path / "2026-12-03"
    today.mkdir()
    assert hashtags.choose(tmp_path, today) == "C"
    assert json.loads((today / "hashtags.json").read_text())["set"] == "C"
    day(tmp_path, "2026-12-03", "C", "m3")
    nxt = tmp_path / "2026-12-04"
    nxt.mkdir()
    assert hashtags.choose(tmp_path, nxt) == "A"


def test_choose_reuses_existing_day_choice(tmp_path):
    today = day(tmp_path, "2026-12-03", "B")
    assert hashtags.choose(tmp_path, today) == "B"
    assert hashtags.choose(tmp_path, today) == "B"


def test_choose_ignores_unpublished_and_non_date_folders(tmp_path):
    day(tmp_path, "2026-12-01", "A")  # 게시 안 함
    day(tmp_path, "demo-reel", "B", "m1")  # 날짜 폴더 아님
    today = tmp_path / "2026-12-03"
    today.mkdir()
    assert hashtags.choose(tmp_path, today) == "A"


def test_tag_line():
    assert hashtags.tag_line("A") == "#CutPick #개발일지 #영상편집자동화 #숏폼편집 #모자이크편집"


def test_collect_skips_manual_and_recent(tmp_path):
    day(tmp_path, "2026-12-10", "A", manual=True)
    day(tmp_path, "2026-12-19", "B", "m2", at="2026-12-19T10:00:00+00:00")
    day(tmp_path, "2026-12-05", None, "m3")  # hashtags.json 없음
    calls = []
    assert hashtags.collect(tmp_path, lambda m: calls.append(m), NOW) == 0
    assert calls == []


def test_collect_saves_insights_once(tmp_path):
    d = day(tmp_path, "2026-12-11", "A", "m1")
    assert hashtags.collect(tmp_path, lambda m: {"views": 12, "reach": 7}, NOW) == 1
    assert json.loads((d / "insights.json").read_text()) == {"views": 12, "reach": 7}
    calls = []
    assert hashtags.collect(tmp_path, lambda m: calls.append(m), NOW) == 0
    assert calls == []


def test_collect_skips_empty_result(tmp_path):
    d = day(tmp_path, "2026-12-11", "A", "m1")
    assert hashtags.collect(tmp_path, lambda m: None, NOW) == 0
    assert not (d / "insights.json").exists()


def fill(base, scores):
    n = 1
    for set_id, views in scores.items():
        for v in views:
            day(base, f"2026-11-{n:02d}", set_id, f"m{n}", views=v)
            n += 1


def test_rotate_replaces_worst_below_80_percent(tmp_path):
    fill(tmp_path, {"A": [100] * 3, "B": [90] * 3, "C": [70] * 3})
    msg = hashtags.rotate(tmp_path, date(2026, 12, 20))
    assert msg
    st = hashtags.load_state(tmp_path)
    assert st["active"] == ["A", "B", "D"]
    assert st["waiting"] == ["E", "F"]
    assert st["retired"] == ["C"]
    assert st["history"][0]["date"] == "2026-12-20"
    assert st["history"][0]["out"] == "C" and st["history"][0]["in"] == "D"
    assert st["history"][0]["why"]


def test_rotate_keeps_when_close(tmp_path):
    fill(tmp_path, {"A": [100] * 3, "B": [90] * 3, "C": [85] * 3})
    assert hashtags.rotate(tmp_path, date(2026, 12, 20)) is None
    assert hashtags.load_state(tmp_path)["active"] == ["A", "B", "C"]


def test_rotate_needs_three_each(tmp_path):
    fill(tmp_path, {"A": [100] * 3, "B": [90] * 3, "C": [10] * 2})
    assert hashtags.rotate(tmp_path, date(2026, 12, 20)) is None


def test_rotate_no_waiting_left(tmp_path):
    hashtags.save_state(tmp_path, {"active": ["A", "B", "C"], "waiting": [], "retired": ["D", "E", "F"]})
    fill(tmp_path, {"A": [100] * 3, "B": [90] * 3, "C": [10] * 3})
    assert hashtags.rotate(tmp_path, date(2026, 12, 20)) is None
    assert hashtags.load_state(tmp_path)["active"] == ["A", "B", "C"]


def test_collect_skips_result_without_views(tmp_path):
    d = day(tmp_path, "2026-12-11", "A", "m1")
    assert hashtags.collect(tmp_path, lambda m: {}, NOW) == 0
    assert not (d / "insights.json").exists()


def test_collect_calls_at_exactly_72_hours(tmp_path):
    day(tmp_path, "2026-12-17", "A", "m1", at="2026-12-17T12:00:00+00:00")
    calls = []
    assert hashtags.collect(tmp_path, lambda m: calls.append(m) or {"views": 1, "reach": 1},
                            datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)) == 1
    assert calls == ["m1"]


def test_choose_does_not_count_manual_day(tmp_path):
    day(tmp_path, "2026-12-01", "A", manual=True)
    today = tmp_path / "2026-12-03"
    today.mkdir()
    assert hashtags.choose(tmp_path, today) == "A"
