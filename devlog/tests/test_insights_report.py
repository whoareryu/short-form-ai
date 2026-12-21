import json
from datetime import date

import httpx
import pytest

from devlog import insights_report as ir
from devlog.publish import Config

DAY = date(2026, 12, 15)  # 화요일
MONDAY = date(2026, 12, 21)
CFG = Config("https://r2.example", "b", "ak", "sk", "17841", "SECRET-TOKEN")


def _post(base, day, kind, media_id, at, source=None, removed=False, ins=None):
    folder = base / day if kind == "devlog" else base / "beforeafter" / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "published.json").write_text(json.dumps({"media_id": media_id, "at": at}))
    if ins is not None:
        (folder / "insights.json").write_text(json.dumps(ins))
    path = base / "posts.json"
    records = json.loads(path.read_text()) if path.exists() else []
    rec = {"date": day, "kind": kind, "media_id": media_id, "source": source}
    if removed:
        rec["removed_at"] = "2026-12-14T00:00:00+00:00"
    path.write_text(json.dumps(records + [rec]))


@pytest.fixture
def base(tmp_path):
    _post(tmp_path, "2026-11-20", "devlog", "old", "2026-11-20T10:00:00+00:00")  # 14일 밖
    _post(tmp_path, "2026-12-12", "devlog", "d12", "2026-12-12T10:00:00+00:00")
    _post(tmp_path, "2026-12-13", "beforeafter", "b13", "2026-12-13T03:00:00+00:00", source="ba-flowers")
    _post(tmp_path, "2026-12-14", "beforeafter", "b14", "2026-12-14T03:00:00+00:00", source="ba-wick", removed=True)
    return tmp_path


def _metrics(views, likes=0):
    return {"metrics": {"views": views, "reach": views // 2, "likes": likes, "comments": 0, "saved": 1,
                        "shares": 0, "ig_reels_avg_watch_time": 3200}}


def _snap(base, day, values, account=None):
    posts = ir.recent_posts(base, day)
    return ir.take(day, posts, lambda p: values[p["media_id"]], lambda: account or {"followers_count": 10})


def test_recent_posts_window_kinds_and_hour(base):
    posts = ir.recent_posts(base, DAY)
    assert [p["media_id"] for p in posts] == ["d12", "b13", "b14"]
    assert posts[0]["hour"] == 19 and posts[1]["hour"] == 12
    assert posts[2]["removed"] and not posts[0]["removed"]


def test_take_does_not_fetch_removed(base):
    asked = []
    snap = ir.take(DAY, ir.recent_posts(base, DAY), lambda p: asked.append(p["media_id"]) or _metrics(1), dict)
    assert asked == ["d12", "b13"]
    assert snap["posts"]["b14"]["removed"] and "metrics" not in snap["posts"]["b14"]


def test_deltas_against_previous_snapshot(base):
    prev = _snap(base, date(2026, 12, 14), {"d12": _metrics(100, 2), "b13": _metrics(40)})
    snap = _snap(base, DAY, {"d12": _metrics(150, 5), "b13": _metrics(40)})
    d = ir.deltas(snap, prev)
    assert d["d12"]["views"] == 50 and d["d12"]["likes"] == 3
    assert d["b13"]["views"] == 0
    assert "ig_reels_avg_watch_time" not in d["d12"]  # 평균 값은 빼지 않는다
    assert "b14" not in d


def test_new_post_counts_from_zero_and_no_previous_means_unknown(base):
    prev = _snap(base, date(2026, 12, 12), {"d12": _metrics(10)})
    prev["posts"].pop("b13", None)
    snap = _snap(base, DAY, {"d12": _metrics(30), "b13": _metrics(40)})
    assert ir.deltas(snap, prev)["b13"]["views"] == 40
    assert ir.deltas(snap, None) == {}


def test_daily_report_marks_removed_and_errors(base):
    prev = _snap(base, date(2026, 12, 14), {"d12": _metrics(100), "b13": _metrics(40)})
    snap = _snap(base, DAY, {"d12": _metrics(2500, 5), "b13": {"error": ir.NO_PERMISSION}},
                 account={"followers_count": 12, "errors": {"profile_views": ir.NO_PERMISSION}})
    prev["account"] = {"followers_count": 10}
    md, slack = ir.daily(base, DAY, snap, prev)
    assert "내림" in md and ir.NO_PERMISSION in md
    assert "2500 (+2400)" in md
    assert "목표 2000" in md and "넘은 편 1" in md
    assert "팔로워 12(+2)" in md and "프로필 방문 권한 없음" in md
    assert "가장 많이 늘어난 게시물: 12-12 개발 일지" in slack
    assert slack.startswith("*CutPick 인스타 일일 보고 2026-12-15*")


def test_slack_text_stays_under_limit(base):
    many = [{"media_id": f"m{i}", "date": "2026-12-14", "kind": "devlog", "source": None, "hour": 19,
             "removed": False} for i in range(400)]
    snap = ir.take(DAY, many, lambda p: _metrics(1234567), dict)
    _, slack = ir.daily(base, DAY, snap, None)
    assert len(slack) <= ir.SLACK_LIMIT
    assert "외" in slack


def test_weekly_groups_by_kind_and_hour_and_suggests(base):
    _post(base, "2026-12-15", "beforeafter", "b15", "2026-12-15T03:00:00+00:00", source="x")
    _post(base, "2026-12-17", "beforeafter", "b17", "2026-12-17T03:00:00+00:00", source="y")
    _post(base, "2026-12-16", "devlog", "d16", "2026-12-16T10:00:00+00:00")
    _post(base, "2026-12-18", "devlog", "d18", "2026-12-18T10:00:00+00:00")
    values = {"d12": _metrics(9999), "b13": _metrics(9999), "b15": _metrics(600), "b17": _metrics(400),
              "d16": _metrics(100), "d18": _metrics(100)}
    snap = _snap(base, MONDAY, values)
    md, slack = ir.weekly(MONDAY, snap)
    assert "2026-W51" in md
    assert "| 전후 비교 | 2 | 500 |" in md  # 12-12·12-13은 지난주 밖, b14는 내려서 빠진다
    assert "| 개발 일지 | 19시 | 2 | 100 |" in md
    assert "전후 비교가 개발 일지보다 평균 조회 5.0배" in md
    assert "목표 2000의 25%" in md
    assert slack.startswith("*CutPick 인스타 주간 보고 2026-W51*")
    assert ir.week_name(MONDAY) == "2026-W51"


def test_hashtag_section_only_with_data(base):
    assert ir.hashtag_lines(base) == []
    d = base / "2026-12-12"
    (d / "hashtags.json").write_text(json.dumps({"set": "A", "tags": "#x"}))
    (d / "insights.json").write_text(json.dumps({"views": 80}))
    lines = "\n".join(ir.hashtag_lines(base))
    assert "| A | 쓰는 중 | 1 | 80 |" in lines


def test_write_reports_files_and_weekly_on_monday(base):
    snap = _snap(base, MONDAY, {"d12": _metrics(1), "b13": _metrics(1)})
    texts = ir.write_reports(base, MONDAY, snap, None, force_weekly=False)
    assert (base / "reports" / "daily-2026-12-21.md").exists()
    assert (base / "reports" / "weekly-2026-W51.md").exists() and len(texts) == 2
    texts = ir.write_reports(base, DAY, _snap(base, DAY, {"d12": _metrics(1), "b13": _metrics(1)}), None, force_weekly=False)
    assert len(texts) == 1


def test_deliver_without_webhook_warns(capsys):
    ir.deliver(["안녕"], None, dry_run=False)
    assert "SLACK_REPORT_WEBHOOK" in capsys.readouterr().err


def test_deliver_dry_run_prints_and_does_not_send(capsys):
    ir.deliver(["보고 본문"], "https://hooks.slack.com/services/SECRET", dry_run=True)
    out = capsys.readouterr()
    assert "보고 본문" in out.out and "SECRET" not in out.out + out.err


def test_deliver_posts_text_and_hides_url_on_failure():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(500 if len(sent) > 1 else 200)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(ir.PublishError) as e:
        ir.deliver(["하나", "둘"], "https://hooks.slack.com/services/SECRET", dry_run=False, client=client)
    assert sent == [{"text": "하나"}, {"text": "둘"}]
    assert "SECRET" not in str(e.value) and "500" in str(e.value)


def _graph(routes):
    def handler(request):
        for key, (status, body) in routes.items():
            if key in str(request.url):
                return httpx.Response(status, json=body)
        return httpx.Response(404, json={})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_media_metrics_falls_back_and_reads_values():
    calls = []

    def handler(request):
        metric = request.url.params["metric"]
        calls.append(metric)
        assert request.headers["Authorization"] == "Bearer SECRET-TOKEN"
        if "likes" in metric:
            return httpx.Response(400, json={"error": {"code": 100, "message": "bad metric"}})
        return httpx.Response(200, json={"data": [{"name": "views", "values": [{"value": 42}]},
                                                  {"name": "reach", "values": [{"value": 30}]}]})

    got = ir.media_metrics(CFG, httpx.Client(transport=httpx.MockTransport(handler)), "m1")
    assert got == {"metrics": {"views": 42, "reach": 30}}
    assert calls[0] == ir.REPORT_METRICS and len(calls) == 2


def test_media_metrics_permission_error():
    client = _graph({"/insights": (400, {"error": {"code": 10, "message": "permission"}})})
    assert ir.media_metrics(CFG, client, "m1") == {"error": ir.NO_PERMISSION}


def test_account_metrics_permission_missing_does_not_fail():
    client = _graph({"/insights": (403, {"error": {"code": 200, "message": "x"}}),
                     "/17841": (200, {"followers_count": 77, "id": "17841"})})
    got = ir.account_metrics(CFG, client)
    assert got["followers_count"] == 77 and got["errors"] == {"profile_views": ir.NO_PERMISSION}


def test_account_metrics_reads_total_value():
    client = _graph({"/insights": (200, {"data": [{"name": "profile_views", "total_value": {"value": 9}}]}),
                     "/17841": (200, {"followers_count": 5})})
    assert ir.account_metrics(CFG, client) == {"followers_count": 5, "profile_views": 9, "errors": {}}


def test_offline_reads_saved_insights(base):
    d = base / "2026-12-12"
    (d / "insights.json").write_text(json.dumps({"views": 80, "reach": 50}))
    snap = ir.take(DAY, ir.recent_posts(base, DAY), ir.offline_fetch, ir.offline_account)
    assert snap["posts"]["d12"]["metrics"] == {"views": 80, "reach": 50}
    assert snap["posts"]["b13"]["error"] == "저장된 값 없음"
    assert snap["account"]["errors"]["followers_count"] == "오프라인"


def test_main_offline_dry_run_writes_reports_not_snapshot(base, capsys):
    assert ir.main(["--date", "2026-12-15", "--offline", "--dry-run", "--base", str(base)]) == 0
    assert (base / "reports" / "daily-2026-12-15.md").exists()
    assert not (base / "insights").exists()
    assert "일일 보고" in capsys.readouterr().out


def _linked_post(base, day, media_id, hook, fmt="comparison_test", cta="search", plan="c-a"):
    _post(base, day, "beforeafter", media_id, f"{day}T03:00:00+00:00", source=f"var-{media_id}")
    path = base / "posts.json"
    records = json.loads(path.read_text())
    records[-1].update(plan_id=plan, tags={"hook": hook, "format": fmt, "cta": cta})
    path.write_text(json.dumps(records))


def test_snapshot_keeps_plan_link(base):
    _linked_post(base, "2026-12-15", "v15", "question")
    snap = _snap(base, DAY, {"d12": _metrics(1), "b13": _metrics(1), "v15": _metrics(5)})
    assert snap["posts"]["v15"]["plan_id"] == "c-a" and snap["posts"]["v15"]["tags"]["hook"] == "question"
    assert "plan_id" not in snap["posts"]["d12"]


def test_weekly_tag_table_and_plan_suggestion(base):
    _linked_post(base, "2026-12-15", "v1", "question")
    _linked_post(base, "2026-12-16", "v2", "question")
    _linked_post(base, "2026-12-17", "v3", "pov")
    _linked_post(base, "2026-12-18", "v4", "pov")
    _post(base, "2026-12-16", "devlog", "d16", "2026-12-16T10:00:00+00:00")
    values = {"d12": _metrics(1), "b13": _metrics(1), "d16": _metrics(9999),
              "v1": _metrics(900), "v2": _metrics(700), "v3": _metrics(100), "v4": _metrics(300)}
    snap = _snap(base, MONDAY, values)
    loop = ir.loop_data(MONDAY, snap)
    assert loop["posts"] == 5 and len(loop["linked"]) == 4 and loop["baseline_views"] == 500
    assert loop["suggest"] == {"hook": "question", "format": None, "cta": None}  # 한 값뿐인 축은 기준선과 같아 보류
    md, slack = ir.weekly(MONDAY, snap)
    assert ir.TAG_SECTION in md and ir.PLAN_SECTION in md
    assert "| hook | question | 2 | 800 | 1.0 | 0.0 |" in md and "| hook | pov | 2 | 200 | 1.0 | 0.0 |" in md
    assert "- hook: **question**(조회 중앙값 800, 연결 게시물 전체 중앙값 500)" in md
    assert "- format: 보류(" in md
    assert "• 기획 제안(연결 4편): hook=question" in slack


def test_weekly_without_linked_posts_still_has_sections(base):
    md, slack = ir.weekly(MONDAY, _snap(base, MONDAY, {"d12": _metrics(1), "b13": _metrics(1)}))
    assert ir.TAG_SECTION in md and "연결된 게시물이 없다" in md and "- hook: 보류(연결된 게시물이 없다)" in md
    assert "기획 제안(연결 0편): 보류" in slack


def test_one_post_per_value_is_not_suggested(base):
    _linked_post(base, "2026-12-15", "v1", "question")
    _linked_post(base, "2026-12-16", "v2", "pov")
    loop = ir.loop_data(MONDAY, _snap(base, MONDAY, {"d12": _metrics(1), "b13": _metrics(1),
                                                     "v1": _metrics(900), "v2": _metrics(100)}))
    assert loop["suggest"]["hook"] is None


def test_weekly_json_written_on_monday(base):
    _linked_post(base, "2026-12-15", "v1", "question")
    snap = _snap(base, MONDAY, {"d12": _metrics(1), "b13": _metrics(1), "v1": _metrics(50)})
    ir.write_reports(base, MONDAY, snap, None, force_weekly=False)
    data = json.loads((base / "reports" / "weekly-2026-W51.json").read_text())
    assert data["week"] == "2026-W51" and data["linked"][0]["plan_id"] == "c-a" and data["linked"][0]["views"] == 50


def test_main_today_puts_token_notice_first(base, capsys, monkeypatch):
    monkeypatch.setattr(ir, "load_config", lambda: CFG)
    monkeypatch.setattr(ir, "check_token", lambda cfg, client: None)
    take = ir.take
    monkeypatch.setattr(ir, "take", lambda day, posts, fetch, account: take(day, posts, ir.offline_fetch,
                                                                           ir.offline_account))
    monkeypatch.setenv("IG_TOKEN_ISSUED", "2000-01-01")
    assert ir.main(["--dry-run", "--base", str(base)]) == 0
    out = capsys.readouterr().out
    assert out.split("\n", 1)[1].startswith("인스타 토큰 교체 필요")  # 보고서 경로 줄 다음, 슬랙 글 맨 앞
    assert not (base / "token-age.json").exists()  # --dry-run은 기록하지 않는다
