"""트렌드 수집 검사 테스트: 기준을 넘는 자료는 통과하고, 모자라거나 겹치거나 할당을 넘긴 자료는 실패한다."""

import json

from harness.checks import trend_check as tc


def write(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def videos(n, categories=5, start=0):
    return [{"source": "youtube", "id": f"v{i}", "title": "t", "category": str(i % categories),
             "published_at": "2026-12-10", "fetched_at": "2026-12-16T10:00:00+09:00"} for i in range(start, start + n)]


def series(n, weeks=52):
    return [{"source": "naver", "id": f"naver:{5000000 + i}", "time_unit": "week",
             "data": [{"period": f"w{k}", "ratio": 1.0} for k in range(weeks)]} for i in range(n)]


def good(data):
    write(data / "youtube_trends.jsonl", videos(500))
    write(data / "quota.jsonl", [{"pt_date": "2026-12-15", "units": 4000}, {"pt_date": "2026-12-15", "units": 4000},
                                 {"pt_date": "2026-12-16", "units": 100}])
    write(data / "naver_shopping.jsonl", series(10))


def test_passes_at_thresholds(tmp_path):
    good(tmp_path)
    r = tc.check(tmp_path)
    assert r["passed"], r["failed"]
    assert r["metrics"]["quota_units_per_day"]["value"] == 8000
    assert tc.main(["--data", str(tmp_path), "--json", str(tmp_path / "out.json")]) == 0


def test_duplicates_and_missing_fields_do_not_count(tmp_path):
    good(tmp_path)
    rows = videos(499) + videos(1)  # v0 두 번
    rows.append({"source": "youtube", "id": "x", "title": "", "category": "1", "published_at": "d", "fetched_at": "f"})
    write(tmp_path / "youtube_trends.jsonl", rows)
    m = tc.check(tmp_path)["metrics"]["trend_items"]
    assert m["value"] == 499 and m["duplicate_rows"] == 1 and not m["passed"]


def test_too_few_categories_fail(tmp_path):
    good(tmp_path)
    write(tmp_path / "youtube_trends.jsonl", videos(600, categories=4))
    r = tc.check(tmp_path)
    assert r["failed"] == ["trend_items"]


def test_quota_over_cap_fails(tmp_path):
    good(tmp_path)
    write(tmp_path / "quota.jsonl", [{"pt_date": "2026-12-15", "units": 8001}])
    assert tc.check(tmp_path)["failed"] == ["quota_units_per_day"]
    assert tc.main(["--data", str(tmp_path), "--json", str(tmp_path / "o.json")]) == 1


def test_missing_quota_log_fails(tmp_path):
    good(tmp_path)
    (tmp_path / "quota.jsonl").unlink()
    assert "quota_units_per_day" in tc.check(tmp_path)["failed"]


def test_short_or_few_series_fail(tmp_path):
    good(tmp_path)
    write(tmp_path / "naver_shopping.jsonl", series(9) + [series(10, weeks=20)[-1]])  # 20주짜리는 세지 않는다
    assert tc.check(tmp_path)["metrics"]["shopping_series"]["value"] == 9
    write(tmp_path / "naver_shopping.jsonl", series(10) + series(10))  # 같은 분야 두 번은 한 번
    assert tc.check(tmp_path)["metrics"]["shopping_series"]["value"] == 10


def test_empty_folder_fails_everything(tmp_path):
    assert tc.check(tmp_path)["failed"] == ["trend_items", "quota_units_per_day", "shopping_series"]
