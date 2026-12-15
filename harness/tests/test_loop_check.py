"""성과 연결 검사 테스트: 연결이 갖춰진 기록은 통과하고, 기획 파일·태그·스냅숏·보고 절이 빠지거나 제안이 빗나가면 실패한다."""

import json

import pytest

from devlog import insights_report as ir
from harness.checks import loop_check as lc

TODAY = "2026-12-22"
TAGS = {"hook": "question", "format": "comparison_test", "cta": "search"}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def rec(media_id, day, kind="beforeafter", source=None, plan_id="c-a", tags=TAGS, **extra):
    r = {"date": day, "kind": kind, "media_id": media_id, "source": source or f"var-{media_id}", **extra}
    if plan_id:
        r["plan_id"] = plan_id
    if tags:
        r["tags"] = tags
    return r


def weekly(base, name, start, end, linked, suggest, baseline, sections=True):
    md = f"# 주간 {name}\n\n{ir.TAG_SECTION}\n\n|표|\n\n{ir.PLAN_SECTION}\n\n- 제안\n" if sections else f"# 주간 {name}\n"
    (base / "reports").mkdir(parents=True, exist_ok=True)
    (base / "reports" / f"weekly-{name}.md").write_text(md, encoding="utf-8")
    write(base / "reports" / f"weekly-{name}.json",
          {"week": name, "start": start, "end": end, "posts": len(linked), "linked": linked,
           "baseline_views": baseline, "suggest": suggest})


def row(views, hook="question"):
    return {"media_id": f"m{views}", "date": "x", "plan_id": "c-a", "views": views,
            "tags": {"hook": hook, "format": "comparison_test", "cta": "search"}}


@pytest.fixture
def base(tmp_path):
    plans = tmp_path / "plans"
    write(plans / "c-a.json", {})
    records = [
        rec("old", "2026-12-14", kind="devlog", source=None, plan_id=None, tags=None),  # 연결 전
        rec("d17", "2026-12-17", kind="devlog", source=None, plan_id=None, tags=None),  # 기획 밖 경로
        rec("p18", "2026-12-18", source="promo-x-1", plan_id=None, tags=None),  # 기획 밖 경로
        rec("gone", "2026-12-18", removed_at="2026-12-19T00:00:00+00:00"),  # 내림
        rec("v17", "2026-12-17"),
        rec("v18", "2026-12-18"),
        rec("v22", TODAY),  # 판정 미룸
    ]
    write(tmp_path / "out" / "posts.json", records)
    write(tmp_path / "out" / "insights" / "2026-12-19.json",
          {"date": "2026-12-19", "posts": {"v17": {"metrics": {"views": 10}}, "v18": {"metrics": {"views": 5}}}})
    weekly(tmp_path / "out", "2026-W51", "2026-12-14", "2026-12-20", [row(100), row(300)],
           {"hook": "question", "format": None, "cta": None}, 200)
    return tmp_path


def run(base, **kw):
    return lc.check(base / "out", base / "plans", TODAY, **kw)


def test_linked_records_pass_and_exclusions_are_counted(base):
    r = run(base)
    assert r["passed"], r["failed"]
    cov = r["metrics"]["insights_coverage"]
    assert cov["value"] == 1.0 and cov["n"] == 2
    assert cov["excluded"] == {"연결 전 게시": 1, "기획 밖 생산 경로": 2, "내림": 1, "판정 미룸(스냅숏 전)": 1}
    assert r["metrics"]["loop_report"]["value"] is True
    assert r["metrics"]["suggestion_hit"]["status"] == "판정 보류"
    assert lc.main(["--base", str(base / "out"), "--plans", str(base / "plans"), "--date", TODAY,
                    "--json", str(base / "r.json")]) == 0


@pytest.mark.parametrize("change, problem", [
    ({"plan_id": "c-missing"}, "기획 파일 없음"),
    ({"plan_id": None}, "기획 ID 없음"),
    ({"tags": {**TAGS, "hook": "unclear"}}, "태그가 분류 체계 밖"),  # 태깅 전용 값은 기획에 못 쓴다
    ({"tags": {"hook": "question"}}, "태그가 분류 체계 밖"),
    ({"media_id": "v-none"}, "스냅숏에 조회수 없음"),
])
def test_broken_link_fails_coverage(base, change, problem):
    path = base / "out" / "posts.json"
    records = json.loads(path.read_text())
    records[5].update(change)  # v18
    if change.get("plan_id") is None and "plan_id" in change:
        del records[5]["plan_id"]
    write(path, records)
    r = run(base)
    cov = r["metrics"]["insights_coverage"]
    assert cov["value"] == 0.5 and "insights_coverage" in r["failed"]
    assert problem in cov["problems"].values()
    assert lc.main(["--base", str(base / "out"), "--plans", str(base / "plans"), "--date", TODAY,
                    "--json", str(base / "r.json")]) == 1


def test_snapshot_before_post_does_not_count(base):
    write(base / "out" / "insights" / "2026-12-19.json",
          {"date": "2026-12-18", "posts": {"v17": {"metrics": {"views": 10}}, "v18": {"metrics": {"views": 5}}}})
    cov = run(base)["metrics"]["insights_coverage"]
    assert cov["problems"] == {"v18": "스냅숏에 조회수 없음"}


def test_new_unlisted_path_counts_in_denominator(base):
    path = base / "out" / "posts.json"
    write(path, json.loads(path.read_text()) + [rec("s19", "2026-12-19", source="series-x-1", plan_id=None, tags=None)])
    cov = run(base)["metrics"]["insights_coverage"]
    assert cov["n"] == 3 and not cov["passed"]


def test_no_target_posts_is_not_a_pass(base):
    write(base / "out" / "posts.json", [rec("d17", "2026-12-17", kind="devlog", source=None, plan_id=None, tags=None)])
    cov = run(base)["metrics"]["insights_coverage"]
    assert cov["value"] is None and cov["passed"] is False and cov["note"]


def test_report_missing_sections_or_json_fails(base):
    weekly(base / "out", "2026-W52", "2026-12-21", "2026-12-27", [], {"hook": None, "format": None, "cta": None},
           None, sections=False)
    r = run(base)
    assert r["metrics"]["loop_report"]["missing"] == [ir.TAG_SECTION, ir.PLAN_SECTION]
    assert "loop_report" in r["failed"]
    weekly(base / "out", "2026-W52", "2026-12-21", "2026-12-27", [], {}, None)
    (base / "out" / "reports" / "weekly-2026-W52.json").write_text("{")
    assert run(base)["metrics"]["loop_report"]["missing"] == ["weekly-2026-W52.json"]


def test_no_weekly_report_fails(tmp_path):
    (tmp_path / "plans").mkdir()
    r = lc.check(tmp_path / "out", tmp_path / "plans", TODAY)
    assert r["metrics"]["loop_report"]["passed"] is False


def _next_week(base, views):
    weekly(base / "out", "2026-W52", "2026-12-21", "2026-12-27", [row(v) for v in views] + [row(1, hook="pov")],
           {"hook": None, "format": None, "cta": None}, 100)


def test_suggestion_hit_judged_from_six(base):
    _next_week(base, [250, 200, 300, 400, 199, 500])  # 따른 6편 중 기준선 200 이상 5편, pov는 따르지 않음
    m = run(base)["metrics"]["suggestion_hit"]
    assert m["n"] == 6 and m["value"] == 5 / 6 and m["passed"] is True


def test_suggestion_hit_below_half_fails(base):
    _next_week(base, [10, 20, 30, 40, 250, 300])
    r = run(base)
    assert r["metrics"]["suggestion_hit"]["passed"] is False and "suggestion_hit" in r["failed"]


def test_suggestion_hit_skips_non_adjacent_weeks(base):
    weekly(base / "out", "2026-W53", "2026-12-28", "2027-01-03", [row(1)] * 6,
           {"hook": None, "format": None, "cta": None}, 1)
    m = run(base)["metrics"]["suggestion_hit"]
    assert m["n"] == 0 and m["status"] == "판정 보류"
