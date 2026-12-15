"""트렌드 수집 테스트. 실제 API는 부르지 않고 httpx.MockTransport로 YouTube·네이버를 흉내 낸다."""

import json
from datetime import datetime, timedelta

import httpx
import pytest

from studio import trends as tr

YT_KEY = "yt-secret-key-123"
NV_ID, NV_KEY = "nv-id-456", "nv-secret-789"
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=tr.KST)  # 태평양 시각 12-15


def clock():
    return NOW


def video(vid: str, cat: str = "22", channel: str = "ch1") -> dict:
    return {"id": vid, "snippet": {"title": f"제목 {vid}", "description": "", "tags": ["리뷰"], "channelId": channel,
                                   "channelTitle": "채널", "publishedAt": "2026-12-10T00:00:00Z", "categoryId": cat},
            "contentDetails": {"duration": "PT34S"},
            "statistics": {"viewCount": "1200", "likeCount": "50", "commentCount": "3"}}


class FakeYouTube:
    """차트 2쪽(c0~c99), 검색어마다 1쪽(s<q>-0~9 + 차트와 겹치는 c0), 상세·채널."""

    def __init__(self, status: int = 200):
        self.calls: list[httpx.Request] = []
        self.status = status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        p = dict(request.url.params)
        if self.status != 200:  # 오류 본문에 키가 섞여 와도 밖으로 새지 않아야 한다
            return httpx.Response(self.status, json={"error": {"message": f"bad {request.url}",
                                                               "errors": [{"reason": "quotaExceeded"}]}})
        kind = request.url.path.rsplit("/", 1)[-1]
        if kind == "videos" and p.get("chart") == "mostPopular":
            page = int(p.get("pageToken", "0"))
            items = [video(f"c{page * 50 + i}", cat=str(page + 1)) for i in range(50)]
            return httpx.Response(200, json={"items": items} | ({"nextPageToken": "1"} if page == 0 else {}))
        if kind == "search":
            q = tr.SEARCH_QUERIES.index(p["q"])
            items = [{"id": {"kind": "youtube#video", "videoId": f"s{q}-{i}"}} for i in range(10)]
            return httpx.Response(200, json={"items": items + [{"id": {"videoId": "c0"}}]})
        if kind == "videos":
            return httpx.Response(200, json={"items": [video(v, cat="26", channel="ch2") for v in p["id"].split(",")]})
        if kind == "channels":
            return httpx.Response(200, json={"items": [{"id": c, "statistics": {"subscriberCount": "18000"}}
                                                       for c in p["id"].split(",")]})
        return httpx.Response(404)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("YOUTUBE_API_KEY", YT_KEY)
    monkeypatch.setenv("NAVER_API_HUB_KEY_ID", NV_ID)
    monkeypatch.setenv("NAVER_API_HUB_KEY", NV_KEY)
    return tmp_path


def run(args, transport, data, capsys=None):
    code = tr.main(args, transport=httpx.MockTransport(transport), clock=clock,
                   env_file=data / "없는.env", data=data)
    return code


def all_text(data, capsys) -> str:
    out = capsys.readouterr()
    return out.out + out.err + "".join(f.read_text(encoding="utf-8") for f in data.glob("*.jsonl"))


def test_youtube_collects_dedups_and_records_quota(env, capsys):
    fake = FakeYouTube()
    assert run(["--youtube"], fake, env) == 0
    rows = tr.read_jsonl(env / tr.YOUTUBE_FILE)
    ids = [r["id"] for r in rows]
    n_search = len(tr.SEARCH_QUERIES)
    assert len(ids) == len(set(ids)) == 100 + 10 * n_search  # 검색에 다시 나온 c0은 한 번만
    first = next(r for r in rows if r["id"] == "c0")
    assert first["via"] == "chart:KR" and first["duration_s"] == 34 and first["views"] == 1200
    assert first["channel_subs"] == 18000 and first["category"] == "1"
    assert {r["category"] for r in rows} == {"1", "2", "26"}

    log = tr.read_jsonl(env / tr.QUOTA_FILE)
    assert len(log) == len(fake.calls)  # 호출마다 한 줄
    methods = [r["method"] for r in log]
    assert methods.count("search.list") == n_search  # 다음 쪽 없으면 더 묻지 않는다
    expected = 2 * 1 + n_search * 100 + methods.count("videos.list") - 2 + methods.count("channels.list")
    assert sum(r["units"] for r in log) == expected
    assert {r["pt_date"] for r in log} == {"2026-12-15"}

    search = next(c for c in fake.calls if c.url.path.endswith("/search"))
    p = dict(search.url.params)
    assert p["videoDuration"] == "short" and p["type"] == "video" and p["regionCode"] == "KR"
    assert p["publishedAfter"] == "2026-11-16T01:00:00Z"
    chart = fake.calls[0].url.params
    assert chart["chart"] == "mostPopular" and chart["regionCode"] == "KR" and chart["key"] == YT_KEY
    assert YT_KEY not in all_text(env, capsys)


def test_stops_before_daily_cap(env, capsys):
    # 오늘(태평양 시각) 이미 7,900단위: 차트 2회(+2)는 되고 search.list(100)는 상한을 넘기므로 부르지 않는다
    (env / tr.QUOTA_FILE).write_text(json.dumps({"pt_date": "2026-12-15", "method": "x", "units": 7900}) + "\n"
                                     + json.dumps({"pt_date": "2026-12-14", "method": "x", "units": 9000}) + "\n")
    fake = FakeYouTube()
    assert run(["--youtube"], fake, env) == 0
    assert not any(c.url.path.endswith("/search") for c in fake.calls)
    assert "상한" in capsys.readouterr().out
    q = tr.Quota(env / tr.QUOTA_FILE, clock=clock)
    assert q.used() <= tr.DAILY_UNIT_CAP
    assert len(tr.read_jsonl(env / tr.YOUTUBE_FILE)) == 100  # 받은 차트는 남긴다


def test_rerun_merges_without_duplicates_and_drops_expired(env):
    old = {"source": "youtube", "id": "old1", "fetched_at": (NOW - timedelta(days=31)).isoformat()}
    keep = {"source": "youtube", "id": "keep1", "fetched_at": (NOW - timedelta(days=5)).isoformat()}
    (env / tr.YOUTUBE_FILE).write_text(json.dumps(old) + "\n" + json.dumps(keep) + "\n")
    assert run(["--youtube"], FakeYouTube(), env) == 0
    assert run(["--youtube"], FakeYouTube(), env) == 0
    ids = [r["id"] for r in tr.read_jsonl(env / tr.YOUTUBE_FILE)]
    assert len(ids) == len(set(ids)) and "old1" not in ids and "keep1" in ids


def test_youtube_error_hides_key(env, capsys):
    assert run(["--youtube"], FakeYouTube(status=403), env) == 1
    text = all_text(env, capsys)
    assert "403" in text and "quotaExceeded" in text and YT_KEY not in text
    assert len(tr.read_jsonl(env / tr.QUOTA_FILE)) == 1  # 실패한 호출도 할당을 쓴다


def test_network_error_hides_key(env, capsys):
    def boom(request):
        raise httpx.ConnectError(f"연결 실패 {request.url}")

    assert run(["--youtube"], boom, env) == 1
    assert YT_KEY not in all_text(env, capsys)


class FakeNaver:
    def __init__(self, status: int = 200):
        self.calls: list[httpx.Request] = []
        self.status = status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.status != 200:
            return httpx.Response(self.status, text=f"denied {request.headers['X-NCP-APIGW-API-KEY']}")
        body = json.loads(request.content)
        data = [{"period": f"w{i}", "ratio": 50.0} for i in range(52)]
        return httpx.Response(200, json={"startDate": body["startDate"], "endDate": body["endDate"], "timeUnit": "week",
                                         "results": [{"title": body["category"][0]["name"],
                                                      "category": body["category"][0]["param"], "data": data}]})


def test_naver_collects_weekly_series(env, capsys):
    fake = FakeNaver()
    assert run(["--naver", "--category", "50000004=가구/인테리어"], fake, env) == 0
    req = fake.calls[0]
    assert str(req.url) == tr.NAVER_URL and req.method == "POST"
    assert req.headers["X-NCP-APIGW-API-KEY-ID"] == NV_ID and req.headers["X-NCP-APIGW-API-KEY"] == NV_KEY
    body = json.loads(req.content)
    assert body == {"startDate": "2025-12-16", "endDate": "2026-12-16", "timeUnit": "week",
                    "category": [{"name": "패션의류", "param": ["50000000"]}]}
    rows = tr.read_jsonl(env / tr.NAVER_FILE)
    assert [r["id"] for r in rows] == ["naver:50000000", "naver:50000002", "naver:50000004"]
    assert len(rows[0]["data"]) == 52
    assert run(["--naver"], FakeNaver(), env) == 0  # 다시 받아도 분야당 한 줄
    assert len(tr.read_jsonl(env / tr.NAVER_FILE)) == 3
    text = all_text(env, capsys)
    assert NV_ID not in text and NV_KEY not in text


def test_naver_error_hides_keys(env, capsys):
    assert run(["--naver"], FakeNaver(status=401), env) == 1
    text = all_text(env, capsys)
    assert "401" in text and NV_KEY not in text and NV_ID not in text


def test_dry_run_calls_nothing(env, capsys):
    def never(request):
        raise AssertionError("부르면 안 된다")

    assert run(["--dry-run"], never, env) == 0
    out = capsys.readouterr().out
    assert "예상 최대" in out and "50000000" in out
    assert YT_KEY not in out and NV_KEY not in out
    assert not list(env.glob("*.jsonl"))


def test_missing_keys(monkeypatch, tmp_path, capsys):
    for k in ("YOUTUBE_API_KEY", "NAVER_API_HUB_KEY_ID", "NAVER_API_HUB_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert run([], FakeYouTube(), tmp_path) == 2
    assert "YOUTUBE_API_KEY" in capsys.readouterr().out


@pytest.mark.parametrize("text,seconds", [("PT34S", 34), ("PT1M5S", 65), ("PT2H", 7200), ("P0D", 0), ("P1DT1S", 86401),
                                          ("", None), ("bad", None)])
def test_duration_seconds(text, seconds):
    assert tr.duration_seconds(text) == seconds
