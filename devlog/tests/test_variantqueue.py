"""변형 대기열 넣기(설계 commerce-3a-posting 3장·4.2): 가짜 검사 실행기로 통과·실패·멈춤·중복·캡션 바이트를 본다."""

import hashlib
import json
import sys
from contextlib import nullcontext
from datetime import datetime

import pytest

from devlog import reelqueue, variantqueue as vq
from devlog.sources import KST

AT = datetime(2026, 12, 17, 7, 10, tzinfo=KST)
TAGS = {"hook": "question", "format": "comparison_test", "cta": "search"}
CAPTION = "※ AI 생성 영상\r\n\n본문  끝\n#가상상품 #AI생성 #CutPick #개발일지\n\n🎵 음악\n".encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


AUDIO = {"music": False, "voice": {"style": "M1", "speed": 1.2}, "sfx": [{"name": "pop", "at": 0.0}], "loudness": -14.0}


def piece(batch, row, video=b"video", caption=CAPTION, link=True):
    d = batch / row
    d.mkdir(parents=True)
    (d / "video.mp4").write_bytes(video + row.encode())
    (d / "caption.txt").write_bytes(caption)
    meta = {"disclosure": {"ad": False}, "audio": AUDIO,
            **({"plan_id": "c-20261217-mug-01", "tags": TAGS} if link else {})}
    (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return d


class Checker:
    """prepost_check 결과를 흉내 낸다. fail에 든 행은 실패."""

    def __init__(self, fail=()):
        self.fail = set(fail)
        self.calls = []

    def __call__(self, folder):
        self.calls.append(folder.name)
        bad = folder.name in self.fail
        return {"pass": not bad, "failed": ["total_seconds"] if bad else [],
                "metrics": {"total_seconds": {"value": 24.5 if bad else 18.0, "passed": not bad}},
                "skipped": ["variant_check"] if bad else [],
                "video_sha256": sha((folder / "video.mp4").read_bytes()),
                "caption_sha256": sha((folder / "caption.txt").read_bytes())}


@pytest.fixture
def setup(tmp_path):
    base, batch = tmp_path / "out", tmp_path / "variants" / "20261217-0100"
    return base, batch


def run(base, batch, check, **kw):
    notes = kw.pop("notes", [])
    kw.setdefault("lock", nullcontext)
    return vq.run(base, batch, check, notify=lambda t, b: notes.append((t, b)), now=lambda: AT, **kw)


def gate_lines(base):
    path = base / vq.GATE_LOG
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_pass_enqueues_with_gate_and_log(setup):
    base, batch = setup
    src = piece(batch, "p-mug__bg-studio")
    notes = []
    assert run(base, batch, Checker(), notes=notes) == 0
    item = base / "queue" / "var-p-mug__bg-studio-20261217-0100"
    meta = reelqueue.read_meta(item)
    assert meta["source"] == "var-p-mug__bg-studio" and meta["short_id"] == "20261217-0100"
    assert meta["plan_id"] == "c-20261217-mug-01" and meta["tags"] == TAGS
    assert meta["audio"] == AUDIO  # 편 meta의 소리 표시를 옮긴다(교차검증 music_free)
    from devlog import codexgate
    assert codexgate.music_free(item, "var")
    gate = json.loads((item / vq.GATE).read_text(encoding="utf-8"))
    assert gate["pass"] is True and gate["video_sha256"] == sha((src / "video.mp4").read_bytes())
    assert vq.gate_problem(item) is None
    [line] = gate_lines(base)
    assert set(line) == {"at", "batch", "row", "source", "pass", "failed", "metrics", "video_sha256", "caption_sha256"}
    assert line["pass"] is True and line["source"] == "var-p-mug__bg-studio" and line["at"] == AT.isoformat()
    assert notes == []


def test_caption_bytes_unchanged(setup):
    base, batch = setup
    src = piece(batch, "r1")
    run(base, batch, Checker())
    item = base / "queue" / "var-r1-20261217-0100"
    assert (item / "caption.txt").read_bytes() == CAPTION == (src / "caption.txt").read_bytes()
    assert gate_lines(base)[0]["caption_sha256"] == sha((item / "caption.txt").read_bytes())


def test_fail_not_enqueued_logged_and_notified(setup):
    base, batch = setup
    bad = piece(batch, "r-bad")
    piece(batch, "r-ok")
    notes = []
    assert run(base, batch, Checker(fail={"r-bad"}), notes=notes) == 0
    assert reelqueue.queued_sources(base) == {"var-r-ok"}
    assert (bad / "video.mp4").exists() and (bad / "meta.json").exists()  # 편 폴더는 그대로
    lines = {x["row"]: x for x in gate_lines(base)}
    assert lines["r-bad"]["pass"] is False and lines["r-bad"]["failed"] == ["total_seconds"]
    assert lines["r-ok"]["pass"] is True
    [(title, body)] = notes
    assert "1편" in title and "r-bad: total_seconds" in body


def test_pause_var_adds_nothing(setup):
    base, batch = setup
    piece(batch, "r1")
    (base / "queue").mkdir(parents=True)
    (base / "queue" / reelqueue.PAUSE_VAR).touch()
    check = Checker()
    assert run(base, batch, check) == 0
    assert check.calls == [] and reelqueue.queued_sources(base) == set() and gate_lines(base) == []


def test_duplicate_source_skipped(setup, tmp_path):
    base, batch = setup
    piece(batch, "r-queued")
    piece(batch, "r-posted")
    piece(batch, "r-new")
    reel = tmp_path / "x.mp4"
    reel.write_bytes(b"x")
    reelqueue.add(base, "var-r-queued", "20261216-0100", reel, "c", {})
    (base / "posts.json").write_text(json.dumps([{"date": "2026-12-16", "kind": "beforeafter", "media_id": "M",
                                                  "source": "var-r-posted"}]), encoding="utf-8")
    check = Checker()
    run(base, batch, check)
    assert check.calls == ["r-new"]
    assert [x["row"] for x in gate_lines(base)] == ["r-new"]


def test_judged_piece_not_rechecked_until_line_removed(setup):
    """검사 실패 편은 다음 밤에 다시 검사·알리지 않는다. gate.jsonl에서 그 줄을 지우면 다시 본다."""
    base, batch = setup
    piece(batch, "r-bad")
    first = []
    run(base, batch, Checker(fail={"r-bad"}), notes=first)
    assert len(first) == 1
    piece(batch, "r-new")
    check, notes = Checker(fail={"r-bad", "r-new"}), []
    run(base, batch, check, notes=notes)
    assert check.calls == ["r-new"]  # 새로 실패한 편만 검사하고 알린다
    [(_, body)] = notes
    assert "r-new" in body and "r-bad" not in body
    other = batch.parent / "20261218-0100"  # 다른 배치의 같은 행은 다시 검사한다
    piece(other, "r-bad")
    check = Checker()
    run(base, other, check)
    assert check.calls == ["r-bad"]
    path = base / vq.GATE_LOG
    keep = [x for x in path.read_text(encoding="utf-8").splitlines()
            if not (json.loads(x)["batch"] == batch.name and json.loads(x)["row"] == "r-new")]
    path.write_text("\n".join(keep) + "\nnot json\n", encoding="utf-8")
    check = Checker()
    run(base, batch, check)
    assert check.calls == ["r-new"]


def test_judged_reads_last_line_per_piece(setup):
    base, _ = setup
    base.mkdir(parents=True)
    (base / vq.GATE_LOG).write_text('{"batch": "b", "row": "r", "pass": false}\n{}\n[1]\n'
                                    '{"batch": "b", "row": "r", "pass": true}\n', encoding="utf-8")
    assert vq.judged(base) == {("b", "r"): {"batch": "b", "row": "r", "pass": True}}
    assert vq.judged(base / "none") == {}


def test_dry_run_touches_nothing(setup, capsys):
    base, batch = setup
    piece(batch, "r-bad")
    piece(batch, "r-ok")
    notes = []
    assert run(base, batch, Checker(fail={"r-bad"}), dry_run=True, notes=notes) == 0
    assert not base.exists() and notes == []
    out = capsys.readouterr().out
    assert "실패  var-r-bad  total_seconds" in out and "통과  var-r-ok" in out


def test_changed_after_check_not_enqueued(setup):
    base, batch = setup
    src = piece(batch, "r1")

    def check(folder):
        result = Checker()(folder)
        (src / "caption.txt").write_bytes(CAPTION + b"x")  # 검사 뒤 바뀜
        return result

    run(base, batch, check)
    assert reelqueue.queued_sources(base) == set()
    [line] = gate_lines(base)
    assert line["pass"] is False and line["failed"] == ["enqueue_sha256"]


def test_lock_wraps_each_check(setup):
    base, batch = setup
    piece(batch, "r1")
    piece(batch, "r2")
    events = []

    class Lock:
        def __enter__(self):
            events.append("in")

        def __exit__(self, *a):
            events.append("out")

    def check(folder):
        events.append(folder.name)
        return Checker()(folder)

    run(base, batch, check, lock=Lock)
    assert events == ["in", "r1", "out", "in", "r2", "out"]


def test_gpu_busy_stops_and_notifies(setup):
    base, batch = setup
    piece(batch, "r1")

    class Busy:
        def __enter__(self):
            raise vq.GpuBusy("30분")

        def __exit__(self, *a):
            return None

    notes = []
    assert run(base, batch, Checker(), lock=Busy, notes=notes) == 1
    assert reelqueue.queued_sources(base) == set() and len(notes) == 1


def test_prepost_command_scope_and_args(tmp_path):
    cmd = vq.prepost_command(tmp_path / "r1", tmp_path / "o.json")
    assert cmd[:3] == ["systemd-run", "--user", "--scope"]
    assert "MemoryMax=17G" in cmd and "MemorySwapMax=0" in cmd
    assert cmd[-6:] == [sys.executable, "-m", "harness.checks.prepost_check", str(tmp_path / "r1"), "--json",
                        str(tmp_path / "o.json")]
    assert vq.prepost_command(tmp_path / "r1", tmp_path / "o.json", scope=False)[0] == sys.executable


def test_run_prepost_reads_json_and_times_out(tmp_path):
    def writes(folder, out, scope):
        return [sys.executable, "-c", f"open({str(out)!r}, 'w').write('{{\"pass\": true}}')"]

    assert vq.run_prepost(tmp_path, command=writes) == {"pass": True}

    def sleeps(folder, out, scope):
        return [sys.executable, "-c", "import time; time.sleep(30)"]

    got = vq.run_prepost(tmp_path, timeout=0.5, command=sleeps)
    assert got["pass"] is False and got["failed"] == ["prepost_error"] and "끝나지 않았다" in got["error"]

    def crashes(folder, out, scope):
        return [sys.executable, "-c", "raise SystemExit(3)"]

    assert vq.run_prepost(tmp_path, command=crashes)["failed"] == ["prepost_error"]


def test_latest_batch(tmp_path):
    for name in ("20261216-0416", "20261216-1902", "20261215-0100"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "batch.json").write_text("{}", encoding="utf-8")
    for name in ("products", "products-v1", "20261217-0100"):  # 배치가 아닌 폴더, batch.json을 아직 안 쓴 배치
        (tmp_path / name).mkdir()
    assert vq.latest_batch(tmp_path).name == "20261216-1902"
    assert vq.latest_batch(tmp_path / "none") is None
