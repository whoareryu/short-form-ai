import json
from datetime import datetime, timedelta, timezone

from devlog import reelqueue

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


def put(base, tmp_path, source, short_id, n):
    reel = tmp_path / f"{source}-{short_id}.mp4"
    reel.write_bytes(b"mp4")
    return reelqueue.add(base, source, short_id, reel, f"캡션 {source}", {"title": "t"}, now=T0 + timedelta(minutes=n))


def test_add_then_items_in_made_order(tmp_path):
    base = tmp_path / "out"
    a = put(base, tmp_path, "camping", "s1", 0)
    b = put(base, tmp_path, "barcelona", "s1", 1)
    assert reelqueue.items(base) == [a, b]
    for d in (a, b):
        assert (d / "reel.mp4").read_bytes() == b"mp4"
        assert (d / "caption.txt").read_text(encoding="utf-8").startswith("캡션")
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        assert meta["title"] == "t" and "made_at" in meta
    assert json.loads((a / "meta.json").read_text())["source"] == "camping"


def test_pick_skips_incomplete_item(tmp_path):
    base = tmp_path / "out"
    ok = put(base, tmp_path, "camping", "s1", 0)
    no_meta = put(base, tmp_path, "camping", "s2", 1)
    (no_meta / "meta.json").unlink()
    no_reel = put(base, tmp_path, "camping", "s3", 2)
    (no_reel / "reel.mp4").unlink()
    assert reelqueue.items(base) == [ok]
    assert reelqueue.pick(base, None) == ok


def test_pick_avoids_same_source_back_to_back(tmp_path):
    base = tmp_path / "out"
    first = put(base, tmp_path, "camping", "s1", 0)
    put(base, tmp_path, "camping", "s2", 1)
    other = put(base, tmp_path, "barcelona", "s1", 2)
    assert reelqueue.pick(base, "camping") == other
    assert reelqueue.pick(base, None) == first


def test_pick_same_source_when_only_choice(tmp_path):
    base = tmp_path / "out"
    only = put(base, tmp_path, "camping", "s1", 0)
    assert reelqueue.pick(base, "camping") == only
    assert reelqueue.pick(tmp_path / "empty", None) is None


def test_used_counts_queue_and_posted(tmp_path):
    base = tmp_path / "out"
    put(base, tmp_path, "camping", "s2", 0)
    posted = base / "beforeafter" / "2026-12-12"
    posted.mkdir(parents=True)
    (posted / "published.json").write_text(
        json.dumps({"source": "camping", "short_id": "short-1", "media_id": "m", "date": "2026-12-12"})
    )
    assert reelqueue.used(base) == {("camping", "s2"), ("camping", "short-1")}
    assert reelqueue.source_count(base, "camping") == 2
    assert reelqueue.source_count(base, "barcelona") == 0


def test_items_skip_published_publishing_and_broken_meta(tmp_path):
    base = tmp_path / "out"
    ok = put(base, tmp_path, "camping", "s1", 0)
    manual = put(base, tmp_path, "camping", "s2", 1)
    (manual / "published.json").write_text(json.dumps({"how": "manual"}))
    pending = put(base, tmp_path, "camping", "s3", 2)
    (pending / "publishing.json").write_text(json.dumps({"container": "C1"}))
    broken = put(base, tmp_path, "camping", "s4", 3)
    (broken / "meta.json").write_text("{깨짐")
    assert reelqueue.items(base) == [ok]
    assert reelqueue.held(base) == [manual, pending, broken]
    assert reelqueue.used(base) == {("camping", "s1"), ("camping", "s2"), ("camping", "s3")}


def test_add_writes_meta_atomically(tmp_path, monkeypatch):
    base = tmp_path / "out"
    replaced = []
    real = reelqueue.os.replace
    monkeypatch.setattr(reelqueue.os, "replace", lambda a, b: (replaced.append((a, b)), real(a, b)))
    d = put(base, tmp_path, "camping", "s1", 0)
    assert replaced == [(d / "meta.json.tmp", d / "meta.json")]
    assert not (d / "meta.json.tmp").exists()


def test_fail_counts_then_moves_to_failed(tmp_path):
    base = tmp_path / "out"
    d = put(base, tmp_path, "camping", "s1", 0)
    assert reelqueue.fail(d) is False
    assert reelqueue._meta(d)["failures"] == 1 and reelqueue.items(base) == [d]
    assert reelqueue.fail(d) is True
    moved = base / "queue" / reelqueue.FAILED / d.name
    assert not d.exists() and reelqueue._meta(moved)["failures"] == 2
    assert reelqueue.items(base) == [] and reelqueue.held(base) == []
    assert reelqueue.used(base) == {("camping", "s1")}


def test_pick_prefers_var_items(tmp_path):
    base = tmp_path / "out"
    old = put(base, tmp_path, "ba-camping", "s1", 0)
    var = put(base, tmp_path, "var-r1", "b1", 5)
    assert reelqueue.items(base) == [old, var]  # 만든 시각 순은 그대로
    assert reelqueue.pick(base, None) == var
    assert reelqueue.pick(base, "var-r1") == old  # 직전과 같은 원본은 피한다


def test_pick_skips_var_when_paused(tmp_path):
    base = tmp_path / "out"
    put(base, tmp_path, "var-r1", "b1", 0)
    (base / "queue" / reelqueue.PAUSE_VAR).touch()
    assert reelqueue.pick(base, None) is None
    other = put(base, tmp_path, "ba-x", "s1", 1)
    assert reelqueue.pick(base, None) == other
    assert len(reelqueue.items(base)) == 2  # 멈춤은 고르기만 막는다


def test_add_keeps_caption_bytes(tmp_path):
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"r")
    text = "a\r\nb\rc\n끝"
    item = reelqueue.add(tmp_path / "out", "var-r", "b", reel, text, {}, extra={"gate.json": "{}"})
    assert (item / "caption.txt").read_bytes() == text.encode()
    assert (item / "gate.json").read_text() == "{}"
