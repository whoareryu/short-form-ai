import json
from datetime import datetime, timezone

import httpx

from devlog import unpublish
from devlog.publish import Config

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
CFG = Config(r2_endpoint="https://acc.r2.cloudflarestorage.com", r2_bucket="media", r2_access_key="AK",
             r2_secret_key="SK", ig_user_id="178", token="T0")
RECORDS = [
    {"date": "2026-12-12", "kind": "beforeafter", "media_id": "M1", "source": "ba-wicklow"},
    {"date": "2026-12-12", "kind": "devlog", "media_id": "D1", "source": None},
    {"date": "2026-12-13", "kind": "beforeafter", "media_id": "M2", "source": "ba-flowers"},
    {"date": "2026-12-14", "kind": "beforeafter", "media_id": "M3", "source": "ba-wicklow"},
]
REELS = [
    {"id": "M3", "caption": "원본 5분 → 숏폼 27초\n\n둘째", "timestamp": "2026-12-14T03:05:54+0000",
     "permalink": "https://www.instagram.com/reel/c/", "media_product_type": "REELS"},
    {"id": "M1", "caption": "원본 5분 → 숏폼 27초\n\n첫째", "timestamp": "2026-12-12T03:00:05+0000",
     "permalink": "https://www.instagram.com/reel/a/", "media_product_type": "REELS"},
    {"id": "X9", "caption": "카드", "timestamp": "2026-12-11T00:00:00+0000", "permalink": "p",
     "media_product_type": "FEED"},
]


def _base(tmp_path):
    base = tmp_path / "out"
    (base / "beforeafter" / "2026-12-14").mkdir(parents=True)
    (base / "posts.json").write_text(json.dumps(RECORDS), encoding="utf-8")
    (base / "beforeafter" / "2026-12-14" / "published.json").write_text(
        json.dumps({"media_id": "M3", "source": "ba-wicklow"}) + "\n", encoding="utf-8")
    return base


class FakeGraph:
    """Instagram API 흉내. 받은 요청을 남긴다. 목록은 두 쪽으로 나눠 준다."""

    def __init__(self, delete_error: dict | None = None):
        self.calls: list[tuple[str, str]] = []
        self.delete_error = delete_error

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "graph.facebook.com" and request.headers["authorization"] == "Bearer T0"
        self.calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.params.get("after") == "x":
            return httpx.Response(200, json={"data": REELS[1:]})
        if request.method == "GET" and request.url.path == "/v27.0/178/media":
            assert "media_product_type" in request.url.params["fields"]
            nxt = "https://graph.facebook.com/v27.0/178/media?after=x"
            return httpx.Response(200, json={"data": REELS[:1], "paging": {"next": nxt}})
        if request.method == "DELETE":
            if self.delete_error:
                return httpx.Response(403, json={"error": self.delete_error})
            return httpx.Response(200, json={"success": True, "deleted_id": request.url.path.rsplit("/", 1)[1]})
        return httpx.Response(404)


def _client(fake):
    return httpx.Client(transport=httpx.MockTransport(fake))


def test_list_reels_follows_paging_keeps_reels_in_time_order():
    reels = unpublish.list_reels(CFG, _client(FakeGraph()))
    assert [m["id"] for m in reels] == ["M1", "M3"]


def test_duplicates_by_record_and_caption_keep_earliest():
    groups = unpublish.duplicates(RECORDS, sorted(REELS[:2], key=lambda m: m["timestamp"]))
    assert {"why": "posts.json 같은 beforeafter+source ba-wicklow", "keep": "M1", "drop": ["M3"]} in groups
    assert {"why": "캡션 첫 줄 같음: 원본 5분 → 숏폼 27초", "keep": "M1", "drop": ["M3"]} in groups
    assert len(groups) == 2


def test_duplicates_skip_removed_records():
    records = [*RECORDS[:3], {**RECORDS[3], "removed_at": "x"}]
    assert unpublish.duplicates(records, []) == []


def test_list_shows_candidates_and_deletes_nothing(tmp_path, capsys):
    base, fake = _base(tmp_path), FakeGraph()
    assert unpublish.run([], base, CFG, _client(fake)) == 0
    out = capsys.readouterr().out
    assert "내림 제안: M3" in out and "--delete M3 --yes" in out
    assert all(method == "GET" for method, _ in fake.calls)
    assert json.loads((base / "posts.json").read_text(encoding="utf-8")) == RECORDS


def test_delete_without_yes_only_prints(tmp_path, capsys):
    base, fake = _base(tmp_path), FakeGraph()
    assert unpublish.run(["--delete", "M3"], base, CFG, _client(fake)) == 0
    assert fake.calls == []
    assert "지울 것: M3 (2026-12-14 beforeafter ba-wicklow)" in capsys.readouterr().out
    assert "removed_at" not in (base / "posts.json").read_text(encoding="utf-8")


def test_delete_with_yes_deletes_and_marks_records(tmp_path):
    base, fake = _base(tmp_path), FakeGraph()
    assert unpublish.run(["--delete", "M3", "--yes"], base, CFG, _client(fake), now=NOW) == 0
    assert fake.calls == [("DELETE", "/v27.0/M3")]
    records = json.loads((base / "posts.json").read_text(encoding="utf-8"))
    assert records[3] == {**RECORDS[3], "removed_at": NOW.isoformat()}
    assert all("removed_at" not in r for r in records[:3])
    marker = json.loads((base / "beforeafter" / "2026-12-14" / "published.json").read_text(encoding="utf-8"))
    assert marker["removed_at"] == NOW.isoformat() and marker["media_id"] == "M3"


def test_delete_permission_error_hints_scope_and_keeps_records(tmp_path, capsys):
    base = _base(tmp_path)
    fake = FakeGraph(delete_error={"code": 10, "message": "Application does not have permission for this action"})
    assert unpublish.run(["--delete", "M3", "--yes"], base, CFG, _client(fake)) == 1
    err = capsys.readouterr().err
    assert "instagram_manage_contents" in err and "T0" not in err
    assert "removed_at" not in (base / "posts.json").read_text(encoding="utf-8")


def test_other_error_has_no_permission_hint():
    res = httpx.Response(400, json={"error": {"code": 100, "error_subcode": 2207073, "message": "Media Type Not Supported"}})
    assert "instagram_manage_contents" not in str(unpublish._fail("지우기", res))
