import io
import json
from datetime import datetime, timezone

import httpx
import pytest
from PIL import Image

from devlog import carousel
from devlog.publish import Config, PublishError

NOW = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)
CAPTION = "이 4가지, 직접 편집하지 마세요.\n1. 긴 영상은 숏폼으로\n\n#CutPick #개발일지 #숏폼편집"
R2 = "acc.r2.cloudflarestorage.com/media/devlog/carousel/pack-01"


def _config() -> Config:
    return Config(r2_endpoint="https://acc.r2.cloudflarestorage.com", r2_bucket="media", r2_access_key="AK",
                  r2_secret_key="SK", ig_user_id="178", token="T0")


def _png(path):
    Image.new("RGBA", (54, 68), (250, 200, 0, 255)).save(path)


def _folder(tmp_path, names=("slide-01.png", "slide-01.mp4", "slide-02.png", "slide-03.png"),
            caption=CAPTION):
    folder = tmp_path / "pack"
    cards = folder / "cards" / "01"
    cards.mkdir(parents=True)
    for name in names:
        if name.endswith(".png"):
            _png(cards / name)
        else:
            (cards / name).write_bytes(b"mp4-" + name.encode())
    (folder / "captions").mkdir()
    (folder / "captions" / "cards-01.txt").write_text(
        f"[게시 캡션]\n{caption}\n\n[댓글 키워드와 DM 문안]\n댓글 키워드: 기능\nDM 본문\n", encoding="utf-8")
    return folder


class FakeMeta:
    """R2와 Instagram API 흉내. 요청을 순서대로 남기고, 컨테이너 상태는 id마다 정한 순서로 돌려준다."""

    def __init__(self, statuses=None):
        self.calls: list[tuple[str, str, object]] = []
        self.statuses = statuses or {}
        self.made = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        body = json.loads(request.content) if request.method == "POST" else None
        if request.method == "PUT":
            body = (request.headers["content-type"], request.content)
        self.calls.append((request.method, f"{host}{path}", body))
        if host.endswith("r2.cloudflarestorage.com"):
            return httpx.Response(200 if request.method == "PUT" else 204)
        assert host == "graph.facebook.com" and request.headers["authorization"] == "Bearer T0"
        if path.endswith("/178/media"):
            self.made += 1
            return httpx.Response(200, json={"id": f"C{self.made}"})
        if path.endswith("/178/media_publish"):
            return httpx.Response(200, json={"id": "M1"})
        container = path.rsplit("/", 1)[1]
        queue = self.statuses.setdefault(container, ["FINISHED"])
        return httpx.Response(200, json={"status_code": queue.pop(0)})

    def steps(self):
        return [f"{m} {u.split('/', 1)[1]}" for m, u, _ in self.calls]


def _client(fake) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(fake))


def _run(folder, fake):
    return carousel.publish_carousel(folder, "01", _config(), _client(fake), sleep=lambda s: None, now=NOW)


def test_slides_prefers_mp4_and_sorts_by_number(tmp_path):
    folder = _folder(tmp_path, names=("slide-10.png", "slide-02.png", "slide-01.png", "slide-02.mp4", "note.png"))
    assert [p.name for p in carousel.slides(folder, "01")] == ["slide-01.png", "slide-02.mp4", "slide-10.png"]


@pytest.mark.parametrize("count", [1, 11])
def test_slides_count_must_be_2_to_10(tmp_path, count):
    folder = _folder(tmp_path, names=[f"slide-{i:02d}.png" for i in range(1, count + 1)])
    with pytest.raises(PublishError, match="2~10"):
        carousel.slides(folder, "01")


def test_caption_between_markers(tmp_path):
    assert carousel.caption(_folder(tmp_path), "01") == CAPTION


def test_caption_needs_markers(tmp_path):
    folder = _folder(tmp_path)
    (folder / "captions" / "cards-01.txt").write_text("[게시 캡션]\n본문\n", encoding="utf-8")
    with pytest.raises(PublishError):
        carousel.caption(folder, "01")


def test_publish_children_then_parent_then_publish(tmp_path):
    fake = FakeMeta(statuses={"C1": ["IN_PROGRESS", "FINISHED"]})
    folder = _folder(tmp_path)
    assert _run(folder, fake) == "M1"
    assert fake.steps() == [
        "PUT media/devlog/carousel/pack-01/slide-01.mp4", "POST v27.0/178/media",
        "PUT media/devlog/carousel/pack-01/slide-02.jpg", "POST v27.0/178/media",
        "PUT media/devlog/carousel/pack-01/slide-03.jpg", "POST v27.0/178/media",
        "GET v27.0/C1", "GET v27.0/C1",  # 동영상 자식만 FINISHED까지 기다린다
        "POST v27.0/178/media", "GET v27.0/C4", "POST v27.0/178/media_publish",
        "DELETE media/devlog/carousel/pack-01/slide-01.mp4", "DELETE media/devlog/carousel/pack-01/slide-02.jpg",
        "DELETE media/devlog/carousel/pack-01/slide-03.jpg"]
    posts = [body for m, u, body in fake.calls if m == "POST"]
    video, image = posts[0], posts[1]
    assert video["media_type"] == "VIDEO" and video["is_carousel_item"] is True and "image_url" not in video
    assert "X-Amz-Signature" in video["video_url"] and "slide-01.mp4" in video["video_url"]
    assert image == {"image_url": image["image_url"], "is_carousel_item": True}
    assert "slide-02.jpg" in image["image_url"]
    assert posts[3] == {"media_type": "CAROUSEL", "children": "C1,C2,C3", "caption": CAPTION}
    assert posts[4] == {"creation_id": "C4"}
    marker = json.loads((folder / "cards" / "01" / "published.json").read_text())
    assert marker["media_id"] == "M1" and marker["slides"] == ["slide-01.mp4", "slide-02.png", "slide-03.png"]
    assert not (folder / "cards" / "01" / "publishing.json").exists()


def test_png_is_uploaded_as_jpeg_and_mp4_as_is(tmp_path):
    fake = FakeMeta()
    _run(_folder(tmp_path), fake)
    puts = [body for m, _, body in fake.calls if m == "PUT"]
    assert puts[0] == ("video/mp4", b"mp4-slide-01.mp4")
    kind, data = puts[1]
    assert kind == "image/jpeg"
    with Image.open(io.BytesIO(data)) as im:
        assert im.format == "JPEG" and im.size == (54, 68)


def test_video_child_error_stops_and_cleans_r2(tmp_path):
    fake = FakeMeta(statuses={"C1": ["IN_PROGRESS", "ERROR"]})
    folder = _folder(tmp_path)
    with pytest.raises(PublishError, match="ERROR"):
        _run(folder, fake)
    steps = fake.steps()
    assert not any("media_publish" in s for s in steps)
    assert sum(s == "POST v27.0/178/media" for s in steps) == 3  # 부모는 만들지 않는다
    assert [s for s in steps if s.startswith("DELETE")] == [
        f"DELETE media/devlog/carousel/pack-01/{n}" for n in ("slide-01.mp4", "slide-02.jpg", "slide-03.jpg")]
    assert not (folder / "cards" / "01" / "published.json").exists()
    assert not (folder / "cards" / "01" / "publishing.json").exists()


def test_video_child_gives_up_after_five_checks(tmp_path):
    fake = FakeMeta(statuses={"C1": ["IN_PROGRESS"] * 10})
    with pytest.raises(PublishError, match="5분"):
        _run(_folder(tmp_path), fake)
    assert sum(s == "GET v27.0/C1" for s in fake.steps()) == 5


def test_upload_failure_midway_cleans_only_uploaded(tmp_path):
    fake = FakeMeta()

    def broken_second_put(request):
        if request.method == "PUT" and request.url.path.endswith("slide-02.jpg"):
            return httpx.Response(500)
        return fake(request)

    with pytest.raises(PublishError, match="R2 올리기 실패"):
        carousel.publish_carousel(_folder(tmp_path), "01", _config(), _client(broken_second_put),
                                  sleep=lambda s: None, now=NOW)
    assert [s for s in fake.steps() if s.startswith("DELETE")] == [
        "DELETE media/devlog/carousel/pack-01/slide-01.mp4"]


def test_child_create_error_has_no_token(tmp_path):
    fake = FakeMeta()

    def rejected(request):
        if request.method == "POST":
            return httpx.Response(400, json={"error": {"message": "Only photo or video can be accepted"}})
        return fake(request)

    with pytest.raises(PublishError) as e:
        carousel.publish_carousel(_folder(tmp_path), "01", _config(), _client(rejected),
                                  sleep=lambda s: None, now=NOW)
    assert "400" in str(e.value) and "T0" not in str(e.value)
    assert ("DELETE", f"{R2}/slide-01.mp4", None) in fake.calls


def test_publish_failure_leaves_pending_marker_and_cleans_r2(tmp_path):
    fake = FakeMeta()
    folder = _folder(tmp_path)

    def broken_publish(request):
        if request.url.path.endswith("/media_publish"):
            raise httpx.ReadTimeout("늦음")
        return fake(request)

    with pytest.raises(httpx.ReadTimeout):
        carousel.publish_carousel(folder, "01", _config(), _client(broken_publish), sleep=lambda s: None, now=NOW)
    assert json.loads((folder / "cards" / "01" / "publishing.json").read_text()) == {
        "container": "C4", "at": NOW.isoformat()}
    assert sum(s.startswith("DELETE") for s in fake.steps()) == 3


def test_refuses_caption_without_fixed_hashtags(tmp_path):
    fake = FakeMeta()
    with pytest.raises(PublishError, match="해시태그"):
        _run(_folder(tmp_path, caption="본문\n#CutPick #숏폼편집"), fake)
    assert fake.calls == []


def test_skips_published_and_stops_on_pending(tmp_path):
    fake, folder = FakeMeta(), _folder(tmp_path)
    (folder / "cards" / "01" / "publishing.json").write_text("{}")
    with pytest.raises(PublishError, match="사람 확인"):
        _run(folder, fake)
    (folder / "cards" / "01" / "published.json").write_text("{}")
    assert _run(folder, fake) is None
    assert fake.calls == []


def test_cli_dry_run_reads_set_without_network(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(carousel, "load_config", lambda: pytest.fail("dry-run은 설정을 읽지 않는다"))
    assert carousel.main([str(_folder(tmp_path)), "1", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "slide-01.mp4\tVIDEO" in out and "slide-02.png\tIMAGE" in out and "#CutPick #개발일지" in out
