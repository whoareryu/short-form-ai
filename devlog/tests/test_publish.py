import json
from datetime import datetime, timezone

import httpx
import pytest

from devlog import publish
from devlog.publish import Config, PublishError, presign_url

NOW = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
TAGS = "#CutPick #개발일지 #영상편집자동화 #숏폼편집 #모자이크편집"


def test_presign_matches_aws_example():
    # AWS SigV4 문서의 미리 서명한 GET 예시(examplebucket/test.txt, 2013-05-24, 86400초)
    url = presign_url("GET", "https://examplebucket.s3.amazonaws.com/test.txt", region="us-east-1",
                      access_key="AKIAIOSFODNN7EXAMPLE", secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
                      expires=86400, now=datetime(2013, 5, 24, tzinfo=timezone.utc))
    assert url.endswith("X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404")


def _config(tmp_path) -> Config:
    return Config(r2_endpoint="https://acc.r2.cloudflarestorage.com", r2_bucket="media", r2_access_key="AK",
                  r2_secret_key="SK", ig_user_id="178", token="T0")


def _out(tmp_path, caption: str = f"본문\n{TAGS}\n") -> object:
    out = tmp_path / "2026-12-11"
    out.mkdir()
    (out / "devlog.mp4").write_bytes(b"mp4")
    (out / "caption.txt").write_text(caption, encoding="utf-8")
    return out


class FakeMeta:
    """R2와 Instagram API 흉내. 받은 요청을 순서대로 남긴다."""

    def __init__(self, statuses=("IN_PROGRESS", "FINISHED")):
        self.calls: list[tuple[str, str]] = []
        self.statuses = list(statuses)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.calls.append((request.method, f"{host}{path}"))
        if host.endswith("r2.cloudflarestorage.com"):
            return httpx.Response(200 if request.method == "PUT" else 204)
        assert host == "graph.facebook.com" and request.headers["authorization"] == "Bearer T0"
        if path.endswith("/178/media"):
            body = json.loads(request.content)
            assert body["media_type"] == "REELS" and "X-Amz-Signature" in body["video_url"]
            assert TAGS in body["caption"]
            return httpx.Response(200, json={"id": "C1"})
        if path.endswith("/C1"):
            return httpx.Response(200, json={"status_code": self.statuses.pop(0)})
        if path.endswith("/178/media_publish"):
            assert json.loads(request.content) == {"creation_id": "C1"}
            return httpx.Response(200, json={"id": "M1"})
        return httpx.Response(404)


def _client(fake) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(fake))


def test_publish_uploads_creates_waits_publishes_and_cleans_up(tmp_path):
    fake, out = FakeMeta(), _out(tmp_path)
    media_id = publish.publish(out, _config(tmp_path), _client(fake), sleep=lambda s: None, now=NOW)
    assert media_id == "M1"
    steps = [f"{m} {u.split('/', 1)[1]}" for m, u in fake.calls]
    assert steps[0] == "PUT media/devlog/2026-12-11.mp4"
    assert steps[-2:] == ["POST v27.0/178/media_publish", "DELETE media/devlog/2026-12-11.mp4"]
    assert json.loads((out / "published.json").read_text())["media_id"] == "M1"


def test_publish_reads_named_video(tmp_path):
    fake, out = FakeMeta(), _out(tmp_path)
    (out / "reel.mp4").write_bytes(b"reel-bytes")
    puts = []
    inner = fake.__call__

    def spy(request):
        if request.method == "PUT":
            puts.append(request.content)
        return inner(request)

    publish.publish(out, _config(tmp_path), _client(spy), sleep=lambda s: None, now=NOW, video="reel.mp4")
    assert puts == [b"reel-bytes"]


def test_publish_skips_when_already_published(tmp_path):
    fake, out = FakeMeta(), _out(tmp_path)
    (out / "published.json").write_text("{}")
    assert publish.publish(out, _config(tmp_path), _client(fake), sleep=lambda s: None, now=NOW) is None
    assert fake.calls == []


def test_publish_refuses_caption_without_fixed_hashtags(tmp_path):
    fake, out = FakeMeta(), _out(tmp_path, caption="본문 #개발일지\n")
    with pytest.raises(PublishError):
        publish.publish(out, _config(tmp_path), _client(fake), sleep=lambda s: None, now=NOW)
    assert fake.calls == []


def test_check_caption_requires_core_only():
    publish.check_caption("본문 #CutPick #개발일지 #아무거나")
    with pytest.raises(PublishError):
        publish.check_caption("본문 #개발일지 #숏폼")


def _insight_client(status, body):
    return _client(lambda r: httpx.Response(status, json=body) if r.headers["authorization"] == "Bearer T0"
                   and r.url.path.endswith("/M1/insights") and r.url.params["metric"] == "views,reach"
                   else httpx.Response(404))


def test_fetch_insights_parses_views_reach(tmp_path):
    body = {"data": [{"name": "views", "values": [{"value": 120}]}, {"name": "reach", "values": [{"value": 80}]}]}
    assert publish.fetch_insights(_config(tmp_path), _insight_client(200, body), "M1") == {"views": 120, "reach": 80}


def test_fetch_insights_empty_is_none(tmp_path):
    assert publish.fetch_insights(_config(tmp_path), _insight_client(200, {"data": []}), "M1") is None


def test_fetch_insights_drops_non_numeric_and_needs_views(tmp_path):
    body = {"data": [{"name": "views", "values": [{"value": 5}]}, {"name": "reach", "values": [{"value": "x"}]}]}
    assert publish.fetch_insights(_config(tmp_path), _insight_client(200, body), "M1") == {"views": 5}
    body = {"data": [{"name": "reach", "values": [{"value": 7}]}]}
    assert publish.fetch_insights(_config(tmp_path), _insight_client(200, body), "M1") is None


def test_fetch_insights_error_raises_without_token(tmp_path):
    client = _client(lambda r: httpx.Response(403, text="권한 없음 " + "x" * 400))
    with pytest.raises(PublishError) as e:
        publish.fetch_insights(_config(tmp_path), client, "M1")
    assert "403" in str(e.value) and "T0" not in str(e.value) and len(str(e.value)) < 400


def test_fetch_insights_reads_extended_metrics(tmp_path):
    seen = []

    def handler(r):
        seen.append(r.url.params["metric"])
        return httpx.Response(200, json={"data": [
            {"name": "views", "values": [{"value": 120}]}, {"name": "reach", "values": [{"value": 90}]},
            {"name": "ig_reels_avg_watch_time", "values": [{"value": 8123}]},
            {"name": "reels_skip_rate", "values": [{"value": 41.5}]}]})

    got = publish.fetch_insights(_config(tmp_path), _client(handler), "M1")
    assert got == {"views": 120, "reach": 90, "ig_reels_avg_watch_time": 8123, "reels_skip_rate": 41.5}
    assert seen == [publish.METRICS]


def test_fetch_insights_falls_back_to_basic_metrics(tmp_path):
    seen = []

    def handler(r):
        seen.append(r.url.params["metric"])
        if r.url.params["metric"] == publish.METRICS:
            return httpx.Response(400, text="metric 지원 안 함")
        return httpx.Response(200, json={"data": [
            {"name": "views", "values": [{"value": 120}]}, {"name": "reach", "values": [{"value": 90}]}]})

    assert publish.fetch_insights(_config(tmp_path), _client(handler), "M1") == {"views": 120, "reach": 90}
    assert seen == [publish.METRICS, publish.BASIC_METRICS]


def test_fetch_insights_error_after_fallback_raises(tmp_path):
    calls = []
    client = _client(lambda r: calls.append(1) or httpx.Response(403, text="권한 없음"))
    with pytest.raises(PublishError) as e:
        publish.fetch_insights(_config(tmp_path), client, "M1")
    assert len(calls) == 2 and "403" in str(e.value) and "T0" not in str(e.value)


def test_fetch_insights_drops_bool_values(tmp_path):
    body = {"data": [{"name": "views", "values": [{"value": 5}]}, {"name": "reels_skip_rate", "values": [{"value": True}]}]}
    client = _client(lambda r: httpx.Response(200, json=body))
    assert publish.fetch_insights(_config(tmp_path), client, "M1") == {"views": 5}


def test_publish_stops_on_container_error_without_publishing(tmp_path):
    fake, out = FakeMeta(statuses=("ERROR",)), _out(tmp_path)
    with pytest.raises(PublishError):
        publish.publish(out, _config(tmp_path), _client(fake), sleep=lambda s: None, now=NOW)
    assert not any("media_publish" in u for _, u in fake.calls)
    assert ("DELETE", "acc.r2.cloudflarestorage.com/media/devlog/2026-12-11.mp4") in fake.calls
    assert not (out / "published.json").exists()


def test_publish_gives_up_after_five_status_checks(tmp_path):
    fake, out = FakeMeta(statuses=["IN_PROGRESS"] * 10), _out(tmp_path)
    with pytest.raises(PublishError):
        publish.publish(out, _config(tmp_path), _client(fake), sleep=lambda s: None, now=NOW)
    assert sum(u.endswith("/C1") for _, u in fake.calls) == 5


def test_load_config_requires_access_token(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("R2_ENDPOINT_URL=https://acc.r2.cloudflarestorage.com\nR2_BUCKET=media\nR2_ACCESS_KEY_ID=AK\n"
                   "R2_SECRET_ACCESS_KEY=SK\nIG_USER_ID=178\n")
    for k in ("R2_ENDPOINT_URL", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "IG_USER_ID", "IG_ACCESS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(PublishError, match="IG_ACCESS_TOKEN"):
        publish.load_config(env)


def test_publish_keeps_media_id_when_r2_delete_fails(tmp_path, capsys):
    fake, out = FakeMeta(), _out(tmp_path)

    def broken_delete(request):
        if request.method == "DELETE":
            raise httpx.ConnectError("끊김")
        return fake(request)

    assert publish.publish(out, _config(tmp_path), _client(broken_delete), sleep=lambda s: None, now=NOW) == "M1"
    assert json.loads((out / "published.json").read_text())["media_id"] == "M1"
    assert not (out / "publishing.json").exists()
    assert "R2" in capsys.readouterr().err


def test_publish_warns_on_r2_delete_status(tmp_path, capsys):
    fake, out = FakeMeta(), _out(tmp_path)

    def bad_delete(request):
        return httpx.Response(500) if request.method == "DELETE" else fake(request)

    assert publish.publish(out, _config(tmp_path), _client(bad_delete), sleep=lambda s: None, now=NOW) == "M1"
    assert "R2" in capsys.readouterr().err


def test_publish_leaves_publishing_marker_when_media_publish_fails(tmp_path):
    fake, out = FakeMeta(), _out(tmp_path)

    def broken_publish(request):
        if request.url.path.endswith("/media_publish"):
            raise httpx.ReadTimeout("늦음")
        return fake(request)

    with pytest.raises(httpx.ReadTimeout):
        publish.publish(out, _config(tmp_path), _client(broken_publish), sleep=lambda s: None, now=NOW)
    marker = json.loads((out / "publishing.json").read_text())
    assert marker == {"container": "C1", "at": NOW.isoformat()}
    assert not (out / "published.json").exists()


def test_publish_stops_when_publishing_marker_left(tmp_path):
    fake, out = FakeMeta(), _out(tmp_path)
    (out / "publishing.json").write_text(json.dumps({"container": "C1", "at": NOW.isoformat()}))
    with pytest.raises(PublishError, match="사람 확인"):
        publish.publish(out, _config(tmp_path), _client(fake), sleep=lambda s: None, now=NOW)
    assert fake.calls == []
    assert (out / "publishing.json").exists()


@pytest.mark.parametrize("status, body", [
    (400, {"error": {"message": "Invalid OAuth access token", "code": 190}}),
    (500, {"error": {"message": "서버 오류"}}),
    (200, {"error": {"message": "Invalid OAuth access token", "code": 190}}),
])
def test_publish_stops_at_once_when_status_check_fails(tmp_path, status, body):
    fake, out = FakeMeta(), _out(tmp_path)

    def rejected_status(request):
        if request.url.path.endswith("/C1"):
            fake.calls.append((request.method, f"{request.url.host}{request.url.path}"))
            return httpx.Response(status, json=body)
        return fake(request)

    with pytest.raises(PublishError) as e:
        publish.publish(out, _config(tmp_path), _client(rejected_status), sleep=lambda s: None, now=NOW)
    assert f"({status})" in str(e.value) and "5분" not in str(e.value) and "T0" not in str(e.value)
    assert sum(u.endswith("/C1") for _, u in fake.calls) == 1
    assert not any("media_publish" in u for _, u in fake.calls)
    assert ("DELETE", "acc.r2.cloudflarestorage.com/media/devlog/2026-12-11.mp4") in fake.calls
    assert not (out / "publishing.json").exists()


def test_check_token_asks_me_with_bearer(tmp_path):
    seen = []

    def handler(r):
        seen.append((r.url.path, dict(r.url.params), r.headers["authorization"]))
        return httpx.Response(200, json={"id": "1"})

    publish.check_token(_config(tmp_path), _client(handler))
    assert seen == [(f"/{publish.VERSION}/me", {"fields": "id"}, "Bearer T0")]


def test_check_token_failure_raises_without_token(tmp_path):
    body = {"error": {"message": "Error validating access token: Session has expired", "code": 190}}
    client = _client(lambda r: httpx.Response(400, json=body))
    with pytest.raises(PublishError) as e:
        publish.check_token(_config(tmp_path), client)
    assert "400" in str(e.value) and "Session has expired" in str(e.value) and "T0" not in str(e.value)


def test_graph_error_keeps_only_code_and_message():
    res = httpx.Response(400, json={"error": {"code": 190, "message": "토큰이 만료됐다", "fbtrace_id": "AbC123",
                                              "error_user_msg": "access_token=EAAsecret"}})
    text = publish.graph_error(res)
    assert text == "(400) code=190 토큰이 만료됐다"
    assert "fbtrace" not in text and "EAA" not in text
    assert publish.graph_error(httpx.Response(502, text="<html>access_token=EAAsecret</html>")) == "(502)"


def test_fetch_insights_raises_media_gone_only_for_missing_object():
    import httpx as _httpx
    from devlog import publish as pub

    cfg = pub.Config("https://r2.example", "b", "ak", "sk", "17841", "T")
    gone = {"error": {"code": 100, "message": "Object with ID '1' does not exist, cannot be loaded"}}
    client = _httpx.Client(transport=_httpx.MockTransport(lambda r: _httpx.Response(400, json=gone)))
    with pytest.raises(pub.MediaGone):
        pub.fetch_insights(cfg, client, "1")
    other = {"error": {"code": 100, "message": "metric must be one of"}}
    client = _httpx.Client(transport=_httpx.MockTransport(lambda r: _httpx.Response(400, json=other)))
    with pytest.raises(pub.PublishError) as e:
        pub.fetch_insights(cfg, client, "1")
    assert not isinstance(e.value, pub.MediaGone)
