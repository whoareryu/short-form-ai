import json
from datetime import date

import pytest

from devlog import beforeafter, reelqueue
from llm.claude_cli import LlmError

TODAY = date(2026, 12, 10)


def test_label_rounds_minutes_and_seconds():
    assert beforeafter.label(600, 34.6) == "원본 10분 → 숏폼 35초"
    assert beforeafter.label(20, 12.2) == "원본 1분 → 숏폼 12초"


CREDIT = "A, B · youtu.be/x · CC BY"
MUSIC = "음악: T - X (CC0, Free Music Archive)"


def test_caption_layout():
    assert beforeafter.caption("원본 10분 → 숏폼 35초", "노을만 골랐어요.", CREDIT, MUSIC) == (
        "원본 10분 → 숏폼 35초 ✂️\n\n"
        "노을만 골랐어요.\n\n"
        "긴 영상 한 편 넣으면 숏폼이 나오는 CutPick을 혼자 만들고 있어요.\n"
        "매일 개발 일지는 @cutpick.devlog\n\n"
        "#CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집\n\n"
        f"🎥 원본 영상(CutPick으로 편집): {CREDIT}\n"
        f"🎵 {MUSIC}\n")


def test_caption_without_blurb():
    text = beforeafter.caption("원본 10분 → 숏폼 35초", "", CREDIT, MUSIC)
    assert text.startswith("원본 10분 → 숏폼 35초 ✂️\n\n긴 영상 한 편")


def fake_models(hits):
    calls = iter(hits)
    return (lambda frame: [object()] if next(calls) else []), None


def test_has_face_true_when_any_detection():
    assert beforeafter.has_face("v", fake_models([False, True]), frames=iter([1, 2, 3]))


def test_has_face_false_on_empty_frames():
    assert not beforeafter.has_face("v", fake_models([]), frames=iter([]))


def test_has_face_without_models(monkeypatch):
    monkeypatch.setattr("faces.models.load_models", lambda: None)
    with pytest.raises(RuntimeError, match="얼굴 모델이 없어"):
        beforeafter.has_face("v", None, frames=iter([]))


class Env:
    def __init__(self, tmp_path, shorts=("short-1", "short-2", "short-3")):
        self.root = tmp_path / "repo"
        self.base = tmp_path / "out"
        (self.root / beforeafter.SAMPLES).mkdir(parents=True)
        (self.root / beforeafter.SAMPLES / "silent-camping.mp4").write_bytes(b"v")
        self.shorts = shorts
        self.local_calls = 0

    def local(self, video, out_dir):
        self.local_calls += 1
        (out_dir / "shorts").mkdir(parents=True, exist_ok=True)
        items = [{"short_id": s, "file": f"shorts/{s}.mp4", "hook_title": f"훅 {s}"} for s in self.shorts]
        (out_dir / "report.json").write_text(json.dumps({"shorts": items}), encoding="utf-8")
        return [out_dir / i["file"] for i in items]

    def reel(self, source, short, out, source_label, credit, music):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"reel")
        return out

    def run(self, face=lambda v: False, name="silent-camping", **kw):
        return beforeafter.build(name, self.base, root=self.root, local=self.local, face=face, reel=self.reel,
                                 blurb=lambda credit, hook: "한 줄", seconds=lambda p: 600.0 if "camping" in p.name else 30.0,
                                 today=TODAY, **kw)


def queued(base):
    return {(m["source"], m["short_id"]) for m in map(reelqueue._meta, reelqueue.items(base))}


def test_build_stops_without_face_models(tmp_path):
    env = Env(tmp_path)

    def no_models(video):
        raise RuntimeError("얼굴 모델이 없어 사람이 나오는지 확인할 수 없다")

    with pytest.raises(RuntimeError, match="얼굴 모델"):
        env.run(face=no_models)
    assert reelqueue.items(env.base) == []


def test_build_makes_two_and_skips_used_and_faces(tmp_path, capsys):
    env = Env(tmp_path)
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"x")
    reelqueue.add(env.base, "silent-camping", "short-1", reel, "c", {})
    # 한 편이 이미 있으니 남은 몫은 1
    made = env.run(face=lambda v: v.stem == "short-2")
    assert [p.name for p in made] == ["silent-camping-short-3"]
    assert "short-2" in capsys.readouterr().out
    meta = reelqueue._meta(made[0])
    assert meta["label"] == "원본 10분 → 숏폼 30초" and meta["hook_title"] == "훅 short-3"
    assert (made[0] / "caption.txt").read_text(encoding="utf-8").startswith("원본 10분 → 숏폼 30초 ✂️\n\n한 줄")


def test_build_caps_at_two(tmp_path):
    env = Env(tmp_path, shorts=("s1", "s2", "s3", "s4"))
    assert len(env.run()) == 2


def test_build_skips_local_when_quota_full(tmp_path):
    env = Env(tmp_path)
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"x")
    for s in ("a", "b"):
        reelqueue.add(env.base, "silent-camping", s, reel, "c", {})
    assert env.run() == [] and env.local_calls == 0


def test_build_rejects_unknown_source(tmp_path):
    with pytest.raises(SystemExit, match="출처 목록"):
        Env(tmp_path).run(name="nope")


def test_write_blurb_falls_back_to_empty():
    def failing(*a, **k):
        raise LlmError("x")

    assert beforeafter.write_blurb("c", "h", run=failing) == ""


def ok(text):
    import subprocess

    def run(cmd, **kw):
        out = json.dumps({"type": "result", "result": json.dumps({"blurb": text}, ensure_ascii=False)})
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    return run


def test_write_blurb_checks_text(monkeypatch):
    monkeypatch.setattr(beforeafter, "run_claude", lambda p, s, run=None: {"blurb": "노을만 골랐어요."})
    assert beforeafter.write_blurb("c", "h") == "노을만 골랐어요."
    for bad in ("가" * 81, "#태그 좋아요", "@누구 좋아요"):
        monkeypatch.setattr(beforeafter, "run_claude", lambda p, s, run=None, b=bad: {"blurb": b})
        assert beforeafter.write_blurb("c", "h") == ""
