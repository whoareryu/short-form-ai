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
    assert send.calls == [(other.name, "reel.mp4")]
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


class RealishSender(Sender):
    """실제 publish처럼 published.json이 이미 있으면 None을 돌려준다."""

    def __call__(self, folder, video):
        if (folder / "published.json").exists():
            self.calls.append((folder.name, video))
            return None
        return super().__call__(folder, video)


def test_post_skips_manual_published_queue_item(tmp_path, capsys):
    manual = _queue(tmp_path, "camping", "1")
    (manual / "published.json").write_text(json.dumps({"how": "manual"}))
    other = _queue(tmp_path, "barcelona", "2")
    send = RealishSender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(other.name, "reel.mp4")] and manual.exists()
    assert f"대기열 항목 {manual.name}: 사람 확인 필요" in capsys.readouterr().err
    assert _read(tmp_path)[-1]["source"] == "barcelona"


def test_post_manual_queue_item_falls_back_to_devlog(tmp_path):
    manual = _queue(tmp_path)
    (manual / "published.json").write_text(json.dumps({"how": "manual"}))
    _devlog(tmp_path)
    send = RealishSender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(YESTERDAY, "devlog.mp4")]


def test_post_send_none_tries_next_kind(tmp_path):
    item = _queue(tmp_path)
    _devlog(tmp_path)
    _posts(tmp_path, [{"date": "2026-12-11", "kind": "beforeafter", "media_id": "X", "source": "t"}])
    send = Sender()
    inner = send.__call__

    def none_for_devlog(folder, video):
        if video == "devlog.mp4":
            send.calls.append((folder.name, video))
            return None
        return inner(folder, video)

    assert post.run(TODAY, tmp_path, none_for_devlog) == 0
    assert send.calls == [(YESTERDAY, "devlog.mp4"), (item.name, "reel.mp4")]
    assert _read(tmp_path)[-1]["kind"] == "beforeafter"


def test_post_manual_published_today_counts(tmp_path):
    today = date(2026, 12, 10)
    d = tmp_path / "2026-12-09"
    d.mkdir()
    (d / "devlog.mp4").write_bytes(b"d")
    (d / "caption.txt").write_text("c", encoding="utf-8")
    (tmp_path / "2026-12-10").mkdir()
    (tmp_path / "2026-12-10" / "published.json").write_text(json.dumps({"how": "manual"}))
    send = Sender()
    assert post.run(today, tmp_path, send) == 0
    assert send.calls == []


def test_post_api_published_at_counts_in_kst(tmp_path):
    out = _devlog(tmp_path, name="2026-12-10")
    (out / "published.json").write_text(json.dumps({"how": "api", "media_id": "X", "at": "2026-12-11T15:30:00+00:00"}))
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_beforeafter_folder_counts(tmp_path):
    done = tmp_path / reelqueue.POSTED / "2026-12-12"
    done.mkdir(parents=True)
    (done / "published.json").write_text(json.dumps({"how": "manual"}))
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_beforeafter_failure_tries_devlog(tmp_path, capsys):
    item = _queue(tmp_path)
    out = _devlog(tmp_path)
    send = Sender()
    inner = send.__call__

    def fail_reel(folder, video):
        if video == "reel.mp4":
            send.calls.append((folder.name, video))
            raise PublishError("깨짐")
        return inner(folder, video)

    assert post.run(TODAY, tmp_path, fail_reel) == 0
    assert send.calls == [(item.name, "reel.mp4"), (YESTERDAY, "devlog.mp4")]
    assert (out / "published.json").exists() and reelqueue._meta(item)["failures"] == 1
    assert "게시 실패: 깨짐" in capsys.readouterr().err


def test_post_second_failure_moves_item_to_failed(tmp_path):
    item = _queue(tmp_path)
    other = _queue(tmp_path, "t", "2")
    send = Sender(PublishError("깨짐"))
    assert post.run(TODAY, tmp_path, send) == 1
    _posts(tmp_path, [])
    assert post.run(TODAY, tmp_path, send) == 1
    assert not item.exists() and (tmp_path / "queue" / reelqueue.FAILED / item.name / "reel.mp4").exists()
    assert reelqueue.items(tmp_path) == [other]
    ok = Sender()
    assert post.run(TODAY, tmp_path, ok) == 0
    assert ok.calls == [(other.name, "reel.mp4")]


def test_post_both_kinds_fail_returns_error(tmp_path):
    item = _queue(tmp_path)
    _devlog(tmp_path)
    send = Sender(httpx.ConnectError("끊김"))
    assert post.run(TODAY, tmp_path, send) == 1
    assert send.calls == [(item.name, "reel.mp4"), (YESTERDAY, "devlog.mp4")]
    assert not (tmp_path / post.POSTS).exists()


def test_post_skips_item_left_publishing(tmp_path, capsys):
    stuck = _queue(tmp_path, "camping", "1")
    (stuck / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-11T10:00:00+00:00"}))
    other = _queue(tmp_path, "barcelona", "2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == [(other.name, "reel.mp4")] and stuck.exists()
    assert f"대기열 항목 {stuck.name}: 사람 확인 필요" in capsys.readouterr().err


def test_post_skips_devlog_left_publishing(tmp_path):
    out = _devlog(tmp_path)
    (out / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-11T10:00:00+00:00"}))
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def _ambiguous(folder, video, send):
    send.calls.append((folder.name, video))
    (folder / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-12T10:00:00+00:00"}))
    raise httpx.ReadTimeout("늦음")


def test_post_ambiguous_failure_stops_other_kind(tmp_path, capsys):
    for records in ([], [{"date": "2026-12-11", "kind": "beforeafter", "media_id": "X", "source": "t"}]):
        base = tmp_path / str(len(records))
        base.mkdir()
        _queue(base)
        _devlog(base)
        _posts(base, records)
        send = Sender()
        assert post.run(TODAY, base, lambda f, v: _ambiguous(f, v, send)) == 1
        assert len(send.calls) == 1
        assert "게시 결과를 알 수 없다, 사람 확인 필요" in capsys.readouterr().err
        assert _read(base) == records


def test_post_publishing_marker_today_counts(tmp_path):
    stuck = _queue(tmp_path, "camping", "1")
    (stuck / "publishing.json").write_text(json.dumps({"container": "C1", "at": "2026-12-12T01:00:00+00:00"}))
    _queue(tmp_path, "barcelona", "2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_counts_manual_queue_marker_today(tmp_path):
    manual = _queue(tmp_path, "camping", "1")
    (manual / "published.json").write_text(json.dumps({"how": "manual", "date": "2026-12-12"}))
    _queue(tmp_path, "barcelona", "2")
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_bad_manual_at_uses_folder_date(tmp_path):
    (tmp_path / "2026-12-12").mkdir()
    (tmp_path / "2026-12-12" / "published.json").write_text(json.dumps({"how": "manual", "at": "어제 저녁"}))
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []


def test_post_manual_date_wins_over_folder_name(tmp_path):
    old = tmp_path / "2026-12-10"
    old.mkdir()
    (old / "published.json").write_text(json.dumps({"how": "manual", "date": "2026-12-12"}))
    _devlog(tmp_path)
    send = Sender()
    assert post.run(TODAY, tmp_path, send) == 0
    assert send.calls == []
