import json
from pathlib import Path

import pytest

from devlog import beforeafter, reelqueue
from llm.claude_cli import LlmError



def test_label_rounds_minutes_and_seconds():
    assert beforeafter.label(600, 34.6) == "원본 10분 → 숏폼 35초"
    assert beforeafter.label(20, 12.2) == "원본 1분 → 숏폼 12초"


CREDIT = "A, B · youtu.be/x · CC BY"


def test_caption_layout():
    assert beforeafter.caption("원본 10분 → 숏폼 35초", "노을만 골랐어요.", CREDIT) == (
        "원본 10분 → 숏폼 35초 ✂️\n\n"
        "노을만 골랐어요.\n\n"
        "긴 영상 한 편 넣으면 숏폼이 나오는 CutPick을 혼자 만들고 있어요.\n"
        "매일 개발 일지는 @cutpick.devlog\n\n"
        "#CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집\n\n"
        f"🎥 원본 영상(CutPick으로 편집): {CREDIT}\n")
    assert "🎵" not in beforeafter.caption("x", "", CREDIT)  # 배경음악을 넣지 않는다


def test_caption_without_blurb():
    text = beforeafter.caption("원본 10분 → 숏폼 35초", "", CREDIT)
    assert text.startswith("원본 10분 → 숏폼 35초 ✂️\n\n긴 영상 한 편")


def fake_models(hits):
    calls = iter(hits)
    return (lambda frame: [object()] if next(calls) else []), None


def test_has_face_true_when_any_detection():
    assert beforeafter.has_face("v", fake_models([False, True]), frames=iter([1, 2, 3]))


def test_has_face_false_when_frames_have_no_face():
    assert not beforeafter.has_face("v", fake_models([False, False]), frames=iter([1, 2]))


def test_has_face_raises_on_empty_frames():
    with pytest.raises(RuntimeError, match="프레임을 읽지 못해"):
        beforeafter.has_face("v", fake_models([]), frames=iter([]))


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

    def reel(self, source, short, out, source_label, credit):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"reel")
        return out

    def run(self, face=lambda v: False, name="silent-camping", **kw):
        return beforeafter.build(name, self.base, root=self.root, local=self.local, face=face, reel=self.reel,
                                 blurb=lambda credit, hook: "한 줄", seconds=lambda p: 600.0 if "camping" in p.name else 30.0,
                                 **kw)


def queued(base):
    return {(m["source"], m["short_id"]) for m in map(reelqueue._meta, reelqueue.items(base))}


def test_build_stops_without_face_models(tmp_path):
    env = Env(tmp_path)

    def no_models(video):
        raise RuntimeError("얼굴 모델이 없어 사람이 나오는지 확인할 수 없다")

    with pytest.raises(RuntimeError, match="얼굴 모델"):
        env.run(face=no_models)
    assert reelqueue.items(env.base) == []


def test_build_makes_one_and_skips_faces(tmp_path, capsys):
    env = Env(tmp_path)
    made = env.run(face=lambda v: v.stem == "short-1")
    assert [p.name for p in made] == ["silent-camping-short-2"]
    assert "short-1" in capsys.readouterr().out
    meta = reelqueue._meta(made[0])
    assert meta["label"] == "원본 10분 → 숏폼 30초" and meta["hook_title"] == "훅 short-2"
    # 새 소리 방식 표시: 교차검증이 예전 방식(배경음악 있을 수 있음)으로 보지 않는다
    assert meta["audio"]["music"] is False and meta["audio"]["voice"] is None
    assert [c["name"] for c in meta["audio"]["sfx"]] == ["pop", "whoosh", "whoosh", "ding"]
    from devlog import codexgate
    assert codexgate.music_free(made[0], "beforeafter")
    assert (made[0] / "caption.txt").read_text(encoding="utf-8").startswith("원본 10분 → 숏폼 30초 ✂️\n\n한 줄")


def test_build_caps_at_one(tmp_path):
    """원본당 1편(사용자 결정 2026-12-15)."""
    env = Env(tmp_path, shorts=("s1", "s2", "s3", "s4"))
    assert len(env.run()) == 1


def test_build_skips_local_when_quota_full(tmp_path):
    env = Env(tmp_path)
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"x")
    reelqueue.add(env.base, "silent-camping", "a", reel, "c", {})
    assert env.run() == [] and env.local_calls == 0


def test_build_rejects_unknown_source(tmp_path):
    with pytest.raises(SystemExit, match="출처 목록"):
        Env(tmp_path).run(name="nope")


def test_write_blurb_falls_back_to_empty():
    def failing(*a, **k):
        raise LlmError("x")

    assert beforeafter.write_blurb("c", "h", run=failing) == ""


def test_write_blurb_checks_text(monkeypatch):
    monkeypatch.setattr(beforeafter, "run_claude", lambda p, s, run=None: {"blurb": "노을만 골랐어요."})
    assert beforeafter.write_blurb("c", "h") == "노을만 골랐어요."
    for bad in ("가" * 81, "#태그 좋아요", "@누구 좋아요"):
        monkeypatch.setattr(beforeafter, "run_claude", lambda p, s, run=None, b=bad: {"blurb": b})
        assert beforeafter.write_blurb("c", "h") == ""


def test_build_rejects_source_with_face(tmp_path, capsys):
    env = Env(tmp_path)
    reels = []
    real = env.reel
    env.reel = lambda *a: (reels.append(a), real(*a))[1]
    seen = []

    def face(video):
        seen.append(video)
        return video.name == "silent-camping.mp4"

    assert env.run(face=face) == []
    assert env.local_calls == 0 and reels == [] and reelqueue.items(env.base) == []
    assert seen == [env.root / beforeafter.SAMPLES / "silent-camping.mp4"]
    assert "원본 silent-camping에 사람이 보여 만들지 않는다(사람 없는 원본만 쓴다)" in capsys.readouterr().out


def test_make_reel_mutes_short_audio(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(beforeafter.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    beforeafter.make_reel(tmp_path / "s.mp4", tmp_path / "c.mp4", tmp_path / "o" / "r.mp4", "원본 10분", "A")
    assert len(calls) == 1 and "--mute-short" in calls[0] and "--music" not in calls[0]
