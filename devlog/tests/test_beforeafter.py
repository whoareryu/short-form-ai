import contextlib
import json
from pathlib import Path

import pytest

from devlog import beforeafter, reelqueue
from devlog.tests.test_promoreel import FakeRun
from llm.claude_cli import LlmError, LlmOutputError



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
        self.reels = []
        self.edl = {}  # short_id -> 구간 수(있으면 EDL 파일을 만든다)

    def local(self, video, out_dir):
        self.local_calls += 1
        (out_dir / "shorts").mkdir(parents=True, exist_ok=True)
        items = [{"short_id": s, "file": f"shorts/{s}.mp4", "hook_title": f"훅 {s}"} for s in self.shorts]
        (out_dir / "report.json").write_text(json.dumps({"shorts": items}), encoding="utf-8")
        for short_id, n in self.edl.items():
            (out_dir / "artifacts" / "edl").mkdir(parents=True, exist_ok=True)
            cuts = [{"start": 10.0 * k, "end": 10.0 * k + 3} for k in range(n)]
            (out_dir / "artifacts" / "edl" / f"{short_id}.json").write_text(json.dumps({"cuts": cuts}), encoding="utf-8")
        return [out_dir / i["file"] for i in items]

    def reel(self, source, short, out, source_label, credit, **kw):
        self.reels.append({"source": source, "short": short, "out": out, "label": source_label, "credit": credit, **kw})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"reel")
        return out

    def run(self, face=lambda v: False, name="silent-camping", voice_loader=lambda: None, **kw):
        return beforeafter.build(name, self.base, root=self.root, local=self.local, face=face, reel=self.reel,
                                 blurb=lambda credit, hook: "한 줄", seconds=lambda p: 600.0 if "camping" in p.name else 30.0,
                                 voice_loader=voice_loader, lock=contextlib.nullcontext, **kw)


class FakeVoice:
    """문장마다 2초, 합성하면 빈 wav 대신 이름만 있는 파일."""

    def __init__(self):
        self.said = []

    def seconds(self, text):
        return 2.0

    def synth(self, text, dest):
        self.said.append(text)
        dest.write_bytes(b"wav")
        return dest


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
    # 음성 모델이 없으면 읽을 문장 없이 기본 길이로, 문구는 화면에만
    assert meta["copy"]["hook"] == "10분 캠핑 영상, 30초만 남겼어요" and meta["narration"] == []
    assert [t["text"] for t in meta["timeline"]][:2] == ["10분 캠핑 영상, 30초만 남겼어요", "좋은 장면만 골라 이었어요"]
    assert env.reels[0]["voices"] == [] and env.reels[0]["cuts"] is None
    assert meta["render"]["source"].endswith("silent-camping.mp4") and meta["blurb"] == "한 줄"


def test_build_voices_hook_pick_and_outro(tmp_path):
    """릴스 목소리가 첫 화면 훅, 숏폼 첫머리의 고른 장면 수, 마무리 카드 큰 줄을 읽는다. 훅이 끝나야 숏폼으로 넘어간다."""
    env = Env(tmp_path, shorts=("short-1",))
    env.edl = {"short-1": 9}
    voice = FakeVoice()
    made = env.run(voice_loader=lambda: voice)
    call = env.reels[0]
    assert voice.said == ["10분 캠핑 영상, 30초만 남겼어요", "아홉 장면만 골라 이었어요", "긴 영상 하나만 올리세요"]
    # 훅 2초 + 앞 0.15 + 여유 0.4 = 2.55 → 최소 2.6초, 마무리 0.9 + 2 + 0.4 = 3.3초
    assert call["intro"] == 2.6 and call["outro_seconds"] == 3.3
    assert [round(at, 3) for _, at in call["voices"]] == [0.15, 3.0, 33.5]
    assert call["cuts"].name == "short-1.json" and call["pick"] == "아홉 장면만 골라 이었어요"
    assert call["label"] == "10분 캠핑 영상, 30초만 남겼어요"
    meta = reelqueue._meta(made[0])
    assert meta["audio"]["voice"]["style"] == "M1" and meta["narration"] == voice.said
    assert [c["at"] for c in meta["audio"]["sfx"]] == [0.0, 2.6, 32.6, 33.0]
    assert meta["render"]["cut_count"] == 9


def test_build_skips_watermarked_source(tmp_path, capsys):
    """제작자 워터마크가 보이는 원본은 가리지 않고 쓰지 않는다."""
    env = Env(tmp_path)
    (env.root / beforeafter.SAMPLES / "ba-flowers-macro.mp4").write_bytes(b"v")
    assert env.run(name="ba-flowers-macro") == [] and env.local_calls == 0
    assert "워터마크" in capsys.readouterr().out


def test_build_skips_shorts_outside_clean_span(tmp_path, monkeypatch, capsys):
    """제목 자막·제작자 이름이 나오는 앞뒤(CLEAN 밖)를 고른 숏폼은 건너뛰고, 원본 훑기도 그 구간만 쓴다."""
    monkeypatch.setitem(beforeafter.CLEAN, "silent-camping", (5.0, 50.0))
    env = Env(tmp_path, shorts=("short-1", "short-2", "short-3"))
    env.edl = {"short-1": 9, "short-2": 3}  # 0~83초 구간과 0~23초 구간, short-3은 EDL 없음
    capsys.readouterr()
    assert env.run() == []
    out = capsys.readouterr().out
    assert all(s in out for s in ("short-1", "short-2", "short-3"))
    env.edl = {"short-1": 9, "short-2": 3}
    monkeypatch.setitem(beforeafter.CLEAN, "silent-camping", (0.0, 50.0))
    made = env.run()
    assert [p.name for p in made] == ["silent-camping-short-2"] and env.reels[-1]["scan"] == (0.0, 50.0)
    assert reelqueue._meta(made[0])["render"]["scan"] == [0.0, 50.0]


def test_label_and_hook_floor_minutes():
    """4분 37초 원본은 4분(길이 막대 4:37과 맞게)."""
    assert beforeafter.label(277, 27) == "원본 4분 → 숏폼 27초"
    assert beforeafter.default_copy(277, 27, "드론", 9)["hook"].startswith("4분 드론 영상")


def test_default_copy_passes_wording_rules():
    for args in ((276.5, 27.0, "드론", 9), (211.0, 27.0, "꽃", 12), (600.0, 35.0, None, 0), (600.0, 35.0, "꽃", 25)):
        copy = beforeafter.default_copy(*args)
        assert beforeafter.copy_problems({**copy, "blurb": "꽃만 골랐어요."}, args[1]) == []
    assert beforeafter.default_copy(276.5, 27.0, "드론", 9)["hook"] == "4분 드론 영상, 27초만 남겼어요"


GOOD = {"hook": "4분 드론 영상, 27초로 줄였어요", "pick": "산 능선만 아홉 번 골랐어요",
        "outro": ["긴 영상은 그냥 올리세요", "숏폼은 CutPick이 잘라 줘요"], "blurb": "드론 영상에서 능선만 남겼어요."}


def test_copy_problems_catch_rules_and_changed_facts():
    assert beforeafter.copy_problems(GOOD, 27.0) == []
    assert any("27초" in p for p in beforeafter.copy_problems({**GOOD, "hook": "4분 드론 영상, 짧게 줄였어요"}, 27.0))
    assert any("서술어" in p for p in beforeafter.copy_problems({**GOOD, "pick": "능선 아홉 장면"}, 27.0))
    assert any("blurb" in p for p in beforeafter.copy_problems({**GOOD, "blurb": "#태그 좋아요"}, 27.0))
    assert beforeafter.copy_problems({"hook": "x"}, 27.0)[0].startswith("형식")


def test_write_copy_asks_again_then_gives_up():
    bad = {**GOOD, "hook": "놀라운 드론 영상"}
    run = FakeRun(bad, GOOD)
    facts = {"short_seconds": 27, "source_minutes": 5}
    assert beforeafter.write_copy(facts, ["첫 2초가 약하다"], run)["hook"] == GOOD["hook"]
    sent = [kw["input"] for _, kw in run.claude]
    assert "첫 2초가 약하다" in sent[0] and "놀라운" in sent[1]  # 둘째 물음에 규칙 위반 이유를 더한다
    with pytest.raises(LlmOutputError):
        beforeafter.write_copy(facts, [], FakeRun(bad, bad))


def test_rework_rewrites_copy_caption_and_reel(tmp_path):
    """codex 지적을 받으면 같은 원본·장면으로 문구만 새로 받아 다시 그린다(영상·캡션·meta가 바뀐다)."""
    env = Env(tmp_path, shorts=("short-1",))
    env.edl = {"short-1": 9}
    folder = env.run(voice_loader=FakeVoice)[0]
    before = (folder / "reel.mp4").read_bytes()
    fixed = {**GOOD, "hook": "10분 캠핑 영상, 30초로 줄였어요"}
    run = FakeRun(fixed)

    def reel(source, short, out, label, credit, **kw):
        env.reels.append({"label": label, **kw})
        out.write_bytes(b"new reel")
        return out

    beforeafter.rework(folder, ["첫 2초가 약하다"], run, voice_loader=FakeVoice, lock=contextlib.nullcontext, reel=reel)
    assert "첫 2초가 약하다" in run.claude[0][1]["input"] and "아홉 장면만" in run.claude[0][1]["input"]
    assert env.reels[-1]["label"] == fixed["hook"] and env.reels[-1]["cuts"].name == "short-1.json"
    assert (folder / "reel.mp4").read_bytes() == b"new reel" != before
    meta = reelqueue._meta(folder)
    assert meta["copy"]["hook"] == fixed["hook"] and meta["reworks"] == 1 and meta["notes"] == ["첫 2초가 약하다"]
    assert meta["narration"][0] == fixed["hook"] and meta["blurb"] == fixed["blurb"]
    assert (folder / "caption.txt").read_text(encoding="utf-8").startswith(f"원본 10분 → 숏폼 30초 ✂️\n\n{fixed['blurb']}")
    assert not (folder.parent.parent / "beforeafter-work" / f"rework-{folder.name}").exists()


def test_rework_without_notes_keeps_copy_and_skips_claude(tmp_path):
    env = Env(tmp_path, shorts=("short-1",))
    folder = env.run()[0]
    run = FakeRun()
    beforeafter.rework(folder, [], run, voice_loader=lambda: None, lock=contextlib.nullcontext, reel=env.reel)
    assert run.claude == [] and reelqueue._meta(folder)["copy"]["hook"] == "10분 캠핑 영상, 30초만 남겼어요"


def test_rework_refuses_old_items(tmp_path):
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"x")
    folder = reelqueue.add(tmp_path / "out", "silent-camping", "a", reel, "c", {"label": "x"})
    with pytest.raises(RuntimeError, match="예전 구성"):
        beforeafter.rework(folder, ["x"], FakeRun())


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
    assert "--voice" not in calls[0] and "--cuts" not in calls[0]


def test_make_reel_passes_cuts_voices_and_lengths(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(beforeafter.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    beforeafter.make_reel(tmp_path / "s.mp4", tmp_path / "c.mp4", tmp_path / "r.mp4", "훅", "A", cuts=tmp_path / "e.json",
                          pick="고른 말", outro=["큰 줄", "작은 줄"], voices=[(tmp_path / "v0.wav", 0.15)],
                          intro=2.6, outro_seconds=3.3, scan=(15.0, 262.0))
    cmd = calls[0]
    assert cmd[cmd.index("--cuts") + 1] == str(tmp_path / "e.json") and cmd[cmd.index("--pick-label") + 1] == "고른 말"
    assert cmd[cmd.index("--outro") + 1:cmd.index("--outro") + 3] == ["큰 줄", "작은 줄"]
    assert cmd[cmd.index("--voice") + 1:cmd.index("--voice") + 3] == [str(tmp_path / "v0.wav"), "0.150"]
    assert cmd[cmd.index("--intro") + 1] == "2.60" and cmd[cmd.index("--outro-seconds") + 1] == "3.30"
    assert cmd[cmd.index("--scan") + 1:cmd.index("--scan") + 3] == ["15.00", "262.00"]
