import json
from datetime import date

import httpx

from devlog import post, reelqueue
from devlog.publish import PublishError

TODAY = date(2026, 12, 12)
YESTERDAY = "2026-12-11"


def _devlog(base, name=YESTERDAY, published=False):
    d = base / name
    d.mkdir(parents=True)
    (d / "devlog.mp4").write_bytes(b"d")
    (d / "caption.txt").write_text("c", encoding="utf-8")
    if published:
        (d / "published.json").write_text("{}")
    return d


def _queue(base, source="s", short_id="1"):
    reel = base / f"{source}{short_id}.mp4"
    reel.write_bytes(b"r")
    return reelqueue.add(base, source, short_id, reel, "cap", {})


def _posts(base, records):
    (base / post.POSTS).write_text(json.dumps(records), encoding="utf-8")


def _read(base):
    return json.loads((base / post.POSTS).read_text(encoding="utf-8"))


class Sender:
    """실제 publish처럼 성공하면 폴더에 published.json을 쓰는 가짜."""

    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def __call__(self, folder, video):
        self.calls.append((folder.name, video))
        if self.error:
            raise self.error
        (folder / "published.json").write_text(json.dumps({"date": folder.name, "how": "api", "media_id": "M1"}))
        return "M1"


def test_post_starts_with_beforeafter(tmp_path):
    _devlog(tmp_path)
    item = _queue(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(item.name, "reel.mp4")]
    moved = tmp_path / reelqueue.POSTED / "2026-12-12"
    assert not item.exists() and (moved / "reel.mp4").exists()
    rec = json.loads((moved / "published.json").read_text())
    assert rec["date"] == "2026-12-12" and rec["source"] == "s" and rec["short_id"] == "1"
    assert _read(tmp_path) == [{"date": "2026-12-12", "kind": "beforeafter", "media_id": "M1", "source": "s"}]


def test_post_alternates_to_devlog(tmp_path):
    out = _devlog(tmp_path)
    _queue(tmp_path)
    _posts(tmp_path, [{"date": "2026-12-11", "kind": "beforeafter", "media_id": "X", "source": "s"}])
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(YESTERDAY, "devlog.mp4")]
    assert (out / "published.json").exists()
    assert _read(tmp_path)[-1] == {"date": "2026-12-12", "kind": "devlog", "media_id": "M1", "source": None}


def test_post_falls_back_when_queue_empty(tmp_path):
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(YESTERDAY, "devlog.mp4")]


def test_post_falls_back_when_no_devlog(tmp_path):
    item = _queue(tmp_path)
    _posts(tmp_path, [{"date": "2026-12-11", "kind": "beforeafter", "media_id": "X", "source": "t"}])
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(item.name, "reel.mp4")]


def test_post_nothing_to_post(tmp_path):
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [] and not (tmp_path / post.POSTS).exists()


def test_post_runs_once_per_day(tmp_path):
    _devlog(tmp_path)
    _posts(tmp_path, [{"date": "2026-12-12", "kind": "devlog", "media_id": "X", "source": None}])
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_failure_keeps_queue_item(tmp_path, capsys):
    item = _queue(tmp_path)
    send = Sender(PublishError("깨짐"))
    assert post.run(TODAY, tmp_path, send) == 1
    assert item.exists() and not (tmp_path / post.POSTS).exists()
    assert "게시 실패: 깨짐" in capsys.readouterr().err


def test_post_http_failure_returns_error(tmp_path):
    _queue(tmp_path)
    assert post.run(TODAY, tmp_path, Sender(httpx.ConnectError("끊김"))) == 1


def test_post_skips_old_devlog(tmp_path):
    _devlog(tmp_path, name="2026-12-10")
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_already_published_send_is_not_failure(tmp_path):
    _devlog(tmp_path)
    assert post.run(TODAY, tmp_path, lambda f, v: None) == 0
    assert not (tmp_path / post.POSTS).exists()


def test_next_kinds():
    assert post.next_kinds(None) == ["beforeafter", "devlog"]
    assert post.next_kinds("devlog") == ["beforeafter", "devlog"]
    assert post.next_kinds("beforeafter") == ["devlog", "beforeafter"]


def test_post_avoids_same_source_across_devlog(tmp_path):
    camping = _queue(tmp_path, "camping", "1")
    barcelona = _queue(tmp_path, "barcelona", "2")
    _posts(tmp_path, [{"date": "2026-12-10", "kind": "beforeafter", "media_id": "X", "source": "camping"},
                      {"date": "2026-12-11", "kind": "devlog", "media_id": "Y", "source": None}])
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(barcelona.name, "reel.mp4")] and camping.exists()


def _leftover(base, at):
    item = _queue(base, "old", "9")
    (item / "published.json").write_text(json.dumps({"date": item.name, "how": "api", "media_id": "OLD", "at": at}))
    return item


def test_post_recovers_published_queue_item(tmp_path):
    item = _leftover(tmp_path, "2026-12-11T03:00:00+00:00")
    other = _queue(tmp_path, "new", "1")
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    moved = tmp_path / reelqueue.POSTED / "2026-12-11"
    rec = json.loads((moved / "published.json").read_text())
    assert not item.exists() and rec["date"] == "2026-12-11" and rec["source"] == "old" and rec["short_id"] == "9"
    posts = _read(tmp_path)
    assert posts[0] == {"date": "2026-12-11", "kind": "beforeafter", "media_id": "OLD", "source": "old"}
    assert send.calls == [(other.name, "reel.mp4")] or send.calls[0][1] == "devlog.mp4"
    assert posts[-1]["date"] == "2026-12-12"


def test_post_recovered_today_counts_as_posted(tmp_path):
    _leftover(tmp_path, "2026-12-12T03:00:00+00:00")
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [] and (tmp_path / reelqueue.POSTED / "2026-12-12").exists()


def test_post_records_before_move(tmp_path, monkeypatch):
    import pytest
    _queue(tmp_path)

    def boom(folder, day):
        raise OSError("디스크")

    monkeypatch.setattr(post, "_move_to_posted", boom)
    with pytest.raises(OSError):
        post.run(TODAY, tmp_path, Sender())
    assert _read(tmp_path)[0]["date"] == "2026-12-12"


def test_post_refuses_existing_destination(tmp_path, capsys):
    item = _queue(tmp_path)
    (tmp_path / reelqueue.POSTED / "2026-12-12").mkdir(parents=True)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 1
    assert send.calls == [] and item.exists() and "이미 있다" in capsys.readouterr().err
    assert list((tmp_path / reelqueue.POSTED / "2026-12-12").iterdir()) == []
