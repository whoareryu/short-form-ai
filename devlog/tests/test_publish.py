import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from devlog import publish
from devlog.publish import Config, PublishError, presign_url

NOW = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
HASHTAGS = "#CutPick #영상편집자동화 #숏폼편집 #모자이크편집 #개발일지"


def test_presign_matches_aws_example():
    # AWS SigV4 문서의 미리 서명한 GET 예시(examplebucket/test.txt, 2013-05-24, 86400초)
    url = presign_url("GET", "https://examplebucket.s3.amazonaws.com/test.txt", region="us-east-1",
                      access_key="AKIAIOSFODNN7EXAMPLE", secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
                      expires=86400, now=datetime(2013, 5, 24, tzinfo=timezone.utc))
    assert url.endswith("X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404")


def _config(tmp_path) -> Config:
    return Config(r2_endpoint="https://acc.r2.cloudflarestorage.com", r2_bucket="media", r2_access_key="AK",
                  r2_secret_key="SK", ig_user_id="178", token_file=tmp_path / "token.json", env_token="T0")


def _out(tmp_path, caption: str = f"본문\n{HASHTAGS}\n") -> object:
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
        if path.endswith("/refresh_access_token"):
            return httpx.Response(200, json={"access_token": "T1", "expires_in": 5184000})
        if path.endswith("/178/media"):
            body = json.loads(request.content)
            assert body["media_type"] == "REELS" and "X-Amz-Signature" in body["video_url"]
            assert HASHTAGS in body["caption"]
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


def test_token_refreshes_when_older_than_a_week_and_is_saved(tmp_path):
    cfg = _config(tmp_path)
    cfg.token_file.write_text(json.dumps({"access_token": "T0", "refreshed_at": (NOW - timedelta(days=8)).isoformat()}))
    fake = FakeMeta()
    assert publish.access_token(cfg, _client(fake), NOW) == "T1"
    saved = json.loads(cfg.token_file.read_text())
    assert saved["access_token"] == "T1" and saved["refreshed_at"] == NOW.isoformat()
    assert oct(cfg.token_file.stat().st_mode & 0o777) == "0o600"


def test_token_recent_is_used_as_is(tmp_path):
    cfg = _config(tmp_path)
    cfg.token_file.write_text(json.dumps({"access_token": "T0", "refreshed_at": (NOW - timedelta(days=2)).isoformat()}))
    fake = FakeMeta()
    assert publish.access_token(cfg, _client(fake), NOW) == "T0"
    assert fake.calls == []


def test_token_first_run_takes_env_token_and_tries_refresh(tmp_path):
    cfg, fake = _config(tmp_path), FakeMeta()
    assert publish.access_token(cfg, _client(fake), NOW) == "T1"
    assert json.loads(cfg.token_file.read_text())["access_token"] == "T1"
