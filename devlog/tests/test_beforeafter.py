import contextlib
import json
from pathlib import Path

import pytest

from devlog import beforeafter, reelqueue
from devlog.tests.test_promoreel import FakeRun
from llm.claude_cli import LlmError, LlmOutputError
from tts.voice import REEL_STYLE



def test_label_rounds_minutes_and_seconds():
    assert beforeafter.label(600, 34.6) == "원본 10분 → 숏폼 35초"
    assert beforeafter.label(20, 12.2) == "원본 1분 → 숏폼 12초"


CREDIT = "A, B · youtu.be/x · CC BY 3.0"


def test_caption_layout():
    """피드 캡션: 영상 한 줄 소개와 설명이 먼저, CutPick은 뒤에 짧게. 원본 출처 줄은 넣지 않는다(CC BY 표기는 영상 끝,
    사용자 결정 2026-12-17)."""
    assert beforeafter.caption("원본 10분 → 숏폼 35초", "노을이 천천히 내려앉아요.", "서울 남산의 낮과 밤이에요") == (
        "서울 남산의 낮과 밤이에요\n\n"
        "노을이 천천히 내려앉아요.\n\n"
        "원본 10분 → 숏폼 35초 ✂️\n"
        "긴 영상 한 편 넣으면 숏폼이 나오는 CutPick을 혼자 만들고 있어요.\n"
        "매일 개발 일지는 @cutpick.ai\n\n"
        "#CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집\n")
    assert "🎵" not in beforeafter.caption("x", "")  # 배경음악을 넣지 않는다


def test_end_credit_has_creator_title_url_license_and_edit_note():
    assert beforeafter.end_credit(CREDIT) == "원본: A, B\nyoutu.be/x · CC BY 3.0 · CutPick으로 편집됨"
    from devlog.sources import SOURCE_CREDITS
    for credit in SOURCE_CREDITS.values():  # 제목에 " · "가 없어 세 조각으로 나뉜다
        who, rest = beforeafter.end_credit(credit).split("\n")
        assert who.startswith("원본: ") and "youtu.be/" in rest and "CC BY 3.0" in rest and rest.endswith("편집됨")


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


def test_caption_without_blurb_or_title():
    text = beforeafter.caption("원본 10분 → 숏폼 35초", "")
    assert text.startswith("원본 10분 → 숏폼 35초 ✂️\n긴 영상 한 편")


def _cuts(n, length=3.0, gap=10.0):
    return [{"start": gap * k, "end": gap * k + length} for k in range(n)]


class Env:
    def __init__(self, tmp_path, shorts=("short-1", "short-2", "short-3")):
        self.root = tmp_path / "repo"
        self.base = tmp_path / "out"
        (self.root / beforeafter.SAMPLES).mkdir(parents=True)
        (self.root / beforeafter.SAMPLES / "silent-camping.mp4").write_bytes(b"v")
        self.shorts = shorts
        self.local_calls = 0
        self.reels = []
        self.edl = {s: 9 for s in shorts}  # short_id -> 구간 수(있으면 EDL 파일을 만든다)
        self.track = tmp_path / "music" / "day-bird.mp3"  # 가짜 배경음악(경로만 넘긴다, 새 CC BY 곡)
        self.moods = []

    def music(self, mood):
        self.moods.append(mood)
        return (self.track, 6.0) if self.track else None

    def local(self, video, out_dir):
        self.local_calls += 1
        (out_dir / "shorts").mkdir(parents=True, exist_ok=True)
        items = [{"short_id": s, "file": f"shorts/{s}.mp4", "hook_title": f"훅 {s}"} for s in self.shorts]
        (out_dir / "report.json").write_text(json.dumps({"shorts": items}), encoding="utf-8")
        for short_id, n in self.edl.items():
            (out_dir / "artifacts" / "edl").mkdir(parents=True, exist_ok=True)
            (out_dir / "artifacts" / "edl" / f"{short_id}.json").write_text(json.dumps({"cuts": _cuts(n)}),
                                                                           encoding="utf-8")
        return [out_dir / i["file"] for i in items]

    def reel(self, source, segments, out, title, credit, **kw):
        self.reels.append({"source": source, "segments": json.loads(segments.read_text(encoding="utf-8")), "out": out,
                           "title": title, "credit": credit, **kw})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"reel")
        return out

    def run(self, face=lambda v: False, name="silent-camping", voice_loader=lambda: None, **kw):
        return beforeafter.build(name, self.base, root=self.root, local=self.local, face=face, reel=self.reel,
                                 blurb=lambda credit, title: "한 줄", seconds=lambda p: 600.0 if "camping" in p.name else 30.0,
                                 voice_loader=voice_loader, lock=contextlib.nullcontext, music=self.music, **kw)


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
    # 끝 카드·캡션의 초는 CutPick 숏폼(30초)이 아니라 실제 릴스 길이(18초)
    assert meta["label"] == "원본 10분 → 숏폼 18초" and meta["hook_title"] == "훅 short-2"
    # 음성 모델이 없으면 배경음악만: 원본 분위기(calm) 새 곡, 장면 전환·끝 화면 효과음 없음(2026-12-18 사용자 결정)
    assert meta["audio"]["voice"] is None and meta["narration"] == [] and meta["audio"]["sfx"] == []
    assert meta["audio"]["music"] == {"mood": "calm", "file": "day-bird.mp3", "license": "CC BY", "ducked": False}
    from devlog import codexgate
    assert codexgate.new_audio(made[0], "beforeafter")
    caption = (made[0] / "caption.txt").read_text(encoding="utf-8")
    assert caption.startswith("조용한 캠핑과 해돋이 산행이에요\n\n한 줄\n\n원본 10분 → 숏폼 18초 ✂️\n")
    assert "원본 영상" not in caption and "youtu.be" not in caption
    # 편집 과정 설명 없이 첫 한 줄과 마무리 두 줄만
    assert meta["copy"] == {"hook": "조용한 캠핑과 해돋이 산행이에요", "outro": ["10분 원본이 18초 숏폼이 됐어요", "CutPick 써 보세요"]}
    # timeline text는 화면 글자만(OCR 대조), 가운데 영상 구간은 글 없이
    assert [t["text"] for t in meta["timeline"]] == ["조용한 캠핑과 해돋이 산행이에요", "",
                                                     "10분 원본이 18초 숏폼이 됐어요 / CutPick 써 보세요"]
    call = env.reels[0]
    assert call["credit"] == beforeafter.SOURCE_CREDITS["silent-camping"] and call["voices"] == []
    assert call["music"] == (env.track, 6.0) and meta["render"]["mood"] == "calm"
    assert call["title"] == meta["copy"]["hook"] and call["outro_seconds"] == beforeafter.OUTRO_SECONDS
    assert call["outro"] == meta["copy"]["outro"]  # 그린 끝 카드와 meta 문구가 같다
    # 숏폼은 30초지만 릴스는 20초 이하(MAX_REEL): 0~83초에 고른 9장면 가운데 시간 순으로 고르게 4개를
    # 크로스페이드로 이으면 MAX_BODY(15초)가 되게 4.05초씩
    assert [round(c["end"] - c["start"], 2) for c in call["segments"]] == pytest.approx([4.05] * 4, abs=0.011)
    assert meta["timeline"][-1]["from"] == pytest.approx(15.0, abs=0.02)
    assert meta["reel_seconds"] == pytest.approx(18.0, abs=0.02) and meta["reel_seconds"] <= beforeafter.MAX_REEL
    assert meta["render"]["source"].endswith("silent-camping.mp4") and meta["blurb"] == "한 줄"
    # rework가 쓸 구간과 EDL은 대기열 폴더에 복사해 둔다
    assert meta["render"]["segments"] == "segments.json" and meta["render"]["cut_count"] == 4
    assert json.loads((made[0] / "segments.json").read_text(encoding="utf-8")) == call["segments"]
    assert json.loads((made[0] / "edl.json").read_text(encoding="utf-8")) == {"cuts": _cuts(9)}


def test_build_voices_only_title_and_outro_when_voiced(tmp_path):
    """음성은 기본으로 켜져 있고(VOICED, 2026-12-20 사용자 결정 "Sohee 내레이션") 첫 한 줄과 마무리 작은 줄(CutPick,
    컷픽으로 읽는다)만 읽는다. 마무리 카드는 음성이 끝날 만큼 늘리고, 배경음악은 깔되 음성 밑에서 줄인다."""
    assert beforeafter.VOICED
    env = Env(tmp_path, shorts=("short-1",))
    voice = FakeVoice()
    made = env.run(voice_loader=lambda: voice)
    assert voice.said == ["조용한 캠핑과 해돋이 산행이에요", "컷픽 써 보세요"]
    call = env.reels[0]
    assert [round(at, 3) for _, at in call["voices"]] == pytest.approx([0.15, 15.9], abs=0.02)
    assert call["outro_seconds"] == 3.3  # 0.9 + 2 + 0.4
    meta = reelqueue._meta(made[0])
    assert meta["audio"]["voice"]["style"] == REEL_STYLE
    assert meta["narration"] == ["조용한 캠핑과 해돋이 산행이에요", "CutPick 써 보세요"]  # 화면 글 그대로
    assert call["music"] == (env.track, 6.0)
    assert meta["audio"]["music"] == {"mood": "calm", "file": "day-bird.mp3", "license": "CC BY", "ducked": True}
    assert meta["reel_seconds"] == pytest.approx(18.3, abs=0.02) and meta["reel_seconds"] <= beforeafter.MAX_REEL


def test_outro_and_label_numbers_come_from_reel_length(tmp_path):
    """끝 카드 큰 줄과 캡션의 초는 손으로 쓴 값이 아니라 실제 릴스 길이(장면 + 끝 카드). 음성으로 끝 카드가 3.3초로
    늘면 18.3초 → 18초. 받은 문구의 숫자가 틀려도 그린 카드·meta·캡션은 실제 길이로 맞춘다."""
    env = Env(tmp_path, shorts=("short-1",))
    folder = env.run(voice_loader=lambda: FakeVoice())[0]
    meta = reelqueue._meta(folder)
    seconds = round(meta["reel_seconds"])
    assert seconds == 18 and meta["copy"]["outro"][0] == f"10분 원본이 {seconds}초 숏폼이 됐어요"
    assert env.reels[0]["outro"] == meta["copy"]["outro"] and meta["label"] == f"원본 10분 → 숏폼 {seconds}초"
    assert f"숏폼 {seconds}초" in (folder / "caption.txt").read_text(encoding="utf-8")
    wrong = {"hook": "h", "outro": ["10분 원본이 30초 숏폼이 됐어요", "CutPick 써 보세요"]}
    made = beforeafter.render(tmp_path / "src.mp4", [{"start": 0.0, "end": 5.0}, {"start": 6.0, "end": 11.0}],
                              tmp_path / "x" / "reel.mp4", wrong, beforeafter.SOURCE_CREDITS["silent-camping"],
                              source_seconds=125.0, voice_loader=lambda: None, lock=contextlib.nullcontext,
                              reel=env.reel, music=env.music)
    assert made["reel_seconds"] == 12.6 and made["copy"]["outro"][0] == "2분 원본이 13초 숏폼이 됐어요"
    assert env.reels[-1]["outro"] == made["copy"]["outro"]


def test_voice_uses_fixed_seed_per_line(tmp_path):
    """같은 문장은 실행마다 같은 테이크(시드 고정, explainer SeededVoice)."""
    import numpy as np

    class Draw(FakeVoice):
        def synth(self, text, dest):
            self.said.append(np.random.randint(1 << 30))
            dest.write_bytes(b"wav")
            return dest

    takes = []
    for k in range(2):
        voice = Draw()
        Env(tmp_path / str(k), shorts=("short-1",)).run(voice_loader=lambda: voice)
        takes.append(voice.said)
    assert takes[0] == takes[1] and takes[0][0] != takes[0][1]


def test_render_refuses_reels_over_max(tmp_path, monkeypatch):
    """20초(MAX_REEL)를 넘는 릴스는 만들지 않는다."""
    env = Env(tmp_path)
    monkeypatch.setattr(beforeafter, "MAX_REEL", 17.0)
    with pytest.raises(RuntimeError, match="초를 넘는다"):
        env.run(voice_loader=lambda: FakeVoice())
    assert env.reels == []


def test_build_fails_closed_without_music(tmp_path, capsys, monkeypatch):
    """음성 없는 편은 곡 파일이 없으면 무음으로 만들지 않는다(엔진도 돌리지 않는다)."""
    monkeypatch.setattr(beforeafter, "VOICED", False)
    env = Env(tmp_path)
    env.track = None
    assert env.run() == [] and env.local_calls == 0 and reelqueue.items(env.base) == []
    assert "배경음악 파일이 없다" in capsys.readouterr().out


def test_voiced_without_new_track_has_no_music(tmp_path):
    """새 곡이 없으면 예전 곡으로 돌아가지 않고 배경음악 없이 음성만 넣는다(사용자 결정 2026-12-21)."""
    env = Env(tmp_path, shorts=("short-1",))
    env.track = None
    folder = env.run(voice_loader=lambda: FakeVoice())[0]
    meta = reelqueue._meta(folder)
    assert env.reels[0]["music"] is None and meta["audio"]["music"] is False and meta["narration"]


def test_new_track_skips_old_tracks(tmp_path):
    """분위기 곡 목록에서 예전 곡(OLD_TRACKS)을 빼고 파일이 있는 첫 곡을 고른다. 예전 곡만 있으면 None."""
    assert beforeafter.OLD_TRACKS == {"projector-screen.mp3", "doodles.mp3", "pop-city.mp3"}
    (tmp_path / "projector-screen.mp3").write_bytes(b"m")
    assert beforeafter.new_track("calm", tmp_path) is None
    (tmp_path / "sluice.mp3").write_bytes(b"m")
    (tmp_path / "day-bird.mp3").write_bytes(b"m")
    assert beforeafter.new_track("calm", tmp_path) == (tmp_path / "day-bird.mp3", 148.0)
    line = beforeafter.end_credit(beforeafter.SOURCE_CREDITS["ba-namsan-timelapse"], tmp_path / "day-bird.mp3")
    assert line.splitlines()[-1] == '음악: "Day Bird" by Broke For Free (CC BY 3.0, 편집됨) · freemusicarchive.org'
    for mood in set(beforeafter.MOODS.values()):  # 쓰는 모든 분위기에 새 곡이 있다
        (tmp_path / mood).mkdir()
        for t in __import__("render.music", fromlist=["_TRACKS"])._TRACKS[mood]:
            (tmp_path / mood / t.name).write_bytes(b"m")
        assert beforeafter.new_track(mood, tmp_path / mood)[0].name not in beforeafter.OLD_TRACKS


def test_rework_fails_closed_when_music_is_gone(tmp_path, monkeypatch):
    """게시 전 다시 만들 때 곡 파일이 사라졌으면 실패(예외)로 두어 올리지 않는다."""
    env = Env(tmp_path, shorts=("short-1",))
    folder = env.run()[0]
    monkeypatch.setattr(beforeafter, "VOICED", False)
    with pytest.raises(RuntimeError, match="배경음악 파일이 없다"):
        beforeafter.rework(folder, [], FakeRun(), voice_loader=lambda: None, lock=contextlib.nullcontext,
                           reel=env.reel, music=lambda mood: None)
    assert (folder / "reel.mp4").read_bytes() == b"reel"


def test_moods_cover_every_source_and_exist():
    from render.music import _TRACKS
    assert set(beforeafter.MOODS) == set(beforeafter.SOURCE_CREDITS) and beforeafter.MOODS["ba-namsan-timelapse"] == "calm"
    assert set(beforeafter.MOODS.values()) <= set(_TRACKS)
    names = {t.name for tracks in _TRACKS.values() for t in tracks}
    assert set(beforeafter.MUSIC_CREDITS) <= names  # 크레딧 목록의 곡이 모두 worker 곡 목록에 있다
    # 목록에 없는 CC BY 곡(첫 곡 파일이 없을 때)은 worker 표기를 쓰고 CC0로 적지 않는다
    line = beforeafter.end_credit("A, B · https://x · CC BY 4.0", Path("/m/day-bird.mp3")).splitlines()[-1]
    assert line.startswith('음악: "Day Bird" by Broke For Free (CC BY 3.0') and "CC0" not in line


def test_build_skips_shorts_without_edl(tmp_path, capsys):
    env = Env(tmp_path, shorts=("short-1",))
    env.edl = {}
    assert env.run() == [] and "EDL" in capsys.readouterr().out


def test_build_skips_watermarked_source(tmp_path, capsys):
    """제작자 워터마크가 보이는 원본은 가리지 않고 쓰지 않는다."""
    env = Env(tmp_path)
    (env.root / beforeafter.SAMPLES / "ba-flowers-macro.mp4").write_bytes(b"v")
    assert env.run(name="ba-flowers-macro") == [] and env.local_calls == 0
    assert "워터마크가 보인다" in capsys.readouterr().out


def test_build_skips_source_without_watermark_check(tmp_path, monkeypatch, capsys):
    """워터마크 확인 기록(sources.WATERMARK)이 없는 원본은 쓰지 않는다(fail closed)."""
    monkeypatch.setitem(beforeafter.SOURCE_CREDITS, "new-source", "A, B · youtu.be/y · CC BY 3.0")
    env = Env(tmp_path)
    (env.root / beforeafter.SAMPLES / "new-source.mp4").write_bytes(b"v")
    assert env.run(name="new-source") == [] and env.local_calls == 0
    assert "워터마크 확인 기록이 없다" in capsys.readouterr().out


def test_build_skips_shorts_outside_clean_span(tmp_path, monkeypatch, capsys):
    """제목 자막·제작자 이름이 나오는 앞뒤(CLEAN 밖)를 고른 숏폼은 건너뛰고, 릴스 구간도 그 안에서만 고른다."""
    monkeypatch.setitem(beforeafter.CLEAN, "silent-camping", (5.0, 50.0))
    env = Env(tmp_path, shorts=("short-1", "short-2", "short-3"))
    env.edl = {"short-1": 9, "short-2": 3}  # 0~83초 구간과 0~23초 구간, short-3은 EDL 없음
    capsys.readouterr()
    assert env.run() == []
    out = capsys.readouterr().out
    assert all(s in out for s in ("short-1", "short-2", "short-3"))
    monkeypatch.setitem(beforeafter.CLEAN, "silent-camping", (0.0, 30.0))
    made = env.run()
    assert [p.name for p in made] == ["silent-camping-short-2"]
    assert all(0.0 <= c["start"] and c["end"] <= 30.0 for c in env.reels[-1]["segments"])


def test_reel_segments_keep_time_order_lengths_and_bounds():
    """3초 컷 10개(40~303초) → 시간 순 5개, 각 4~7초, 원본 안, 서로 겹치지 않는다."""
    cuts = [{"start": a, "end": a + 3} for a in (40, 46, 56.5, 76.5, 136.5, 143.5, 213, 223, 293.5, 300)]
    segs = beforeafter.reel_segments(cuts, (0.0, 303.0), 30.0)
    assert len(segs) == 5 and all(4.0 <= s["end"] - s["start"] <= 7.0 for s in segs)
    assert all(a["end"] <= b["start"] for a, b in zip(segs, segs[1:]))
    assert segs[0]["start"] >= 0.0  # 끝 장면(300~303)은 넓히면 원본 끝을 넘어 앞으로 민다
    assert segs[-1] == {"start": 296.68, "end": 303.0}
    # 장면 가운데를 중심으로 넓힌다
    assert segs[0] == {"start": 38.34, "end": 44.66}


def test_reel_segments_count_and_length_limits():
    assert beforeafter.reel_segments([], (0.0, 100.0), 30.0) == []
    one = beforeafter.reel_segments(_cuts(1), (0.0, 100.0), 30.0)
    assert len(one) == 1 and one[0]["end"] - one[0]["start"] == 7.0  # 장면이 적으면 전부, 길이는 7초까지
    many = beforeafter.reel_segments(_cuts(30, gap=20.0), (0.0, 700.0), 60.0)
    assert len(many) == 6 and all(s["end"] - s["start"] == 7.0 for s in many)
    short = beforeafter.reel_segments(_cuts(10), (0.0, 120.0), 12.0)
    assert len(short) == 4 and all(s["end"] - s["start"] == 4.0 for s in short)
    # 붙어 있는 장면은 앞 구간 끝으로 밀고, 원본 안에 자리가 없으면 뺀다
    tight = beforeafter.reel_segments([{"start": 0.0, "end": 3.0}, {"start": 3.0, "end": 6.0}], (0.0, 9.0), 12.0)
    assert tight == [{"start": 0.0, "end": 6.2}]


def test_label_floors_minutes():
    """4분 37초 원본은 4분."""
    assert beforeafter.label(277, 27) == "원본 4분 → 숏폼 27초"
    assert beforeafter.default_copy(277, 27, None)["outro"][0] == "4분 원본이 27초 숏폼이 됐어요"


def test_default_copy_and_titles_pass_wording_rules():
    titles = [*beforeafter.TITLES.values(), None]
    for title, (src, short) in zip(titles, [(276.5, 27.0), (211.0, 27.0), (600.0, 35.0), (320.0, 30.0)] * 2):
        copy = beforeafter.default_copy(src, short, title)
        facts = {"source_minutes": beforeafter.minutes_of(src), "short_seconds": short, "cuts": 5, "scene_facts": {}}
        assert beforeafter.copy_problems({**copy, "blurb": "꽃이 천천히 피어나요."}, facts) == [], title
    assert beforeafter.default_copy(320, 30, None)["hook"] == beforeafter.FALLBACK_TITLE
    assert beforeafter.TITLES["ba-namsan-timelapse"] == "서울 남산의 낮과 밤이에요"


def test_timing_without_voice_keeps_default_outro():
    copy = {"hook": "h", "outro": ["o", "s"]}
    assert beforeafter.timing(copy, 30.0) == (beforeafter.OUTRO_SECONDS, [])
    assert beforeafter.timing(copy, 30.0, lambda t: 2.0) == (3.3, [("h", 0.15), ("s", 30.9)])


GOOD = {"hook": "서울 남산의 낮과 밤이에요", "outro": ["4분 원본이 27초 숏폼이 됐어요", "CutPick이 골라 줬어요"],
        "blurb": "해가 지고 남산타워에 불이 들어와요."}
FACTS = {"source_minutes": 4, "short_seconds": 27, "cuts": 5, "scene_facts": {"cut_seconds": [6.0, 6.0]}}


def test_copy_problems_catch_rules_and_changed_facts():
    def problems(**change):
        return beforeafter.copy_problems({**GOOD, **change}, FACTS)

    assert problems() == []
    assert any("4분" in p for p in problems(outro=["5분 원본이 27초 숏폼이 됐어요", "CutPick이 골라 줬어요"]))
    assert any("27초" in p for p in problems(outro=["4분 원본이 20초 숏폼이 됐어요", "CutPick이 골라 줬어요"]))
    assert any("서술어" in p for p in problems(hook="서울 남산의 낮과 밤"))
    assert any("blurb" in p for p in problems(blurb="#태그 좋아요"))
    assert any("blurb: 숫자는" in p for p in problems(blurb="4K 타임랩스예요."))
    assert any("고른 장면은 5개" in p for p in problems(blurb="열두 장면을 이었어요."))
    assert beforeafter.copy_problems({"hook": "x"}, FACTS)[0].startswith("형식")


def test_write_copy_asks_again_then_gives_up():
    bad = {**GOOD, "hook": "놀라운 남산 영상"}
    run = FakeRun(bad, GOOD)
    assert beforeafter.write_copy(FACTS, ["첫 2초가 약하다"], run) == GOOD
    sent = [kw["input"] for _, kw in run.claude]
    assert "첫 2초가 약하다" in sent[0] and "놀라운" in sent[1]  # 둘째 물음에 규칙 위반 이유를 더한다
    with pytest.raises(LlmOutputError):
        beforeafter.write_copy(FACTS, [], FakeRun(bad, bad))


def test_rework_rewrites_copy_caption_and_reel(tmp_path):
    """codex 지적을 받으면 같은 원본·구간으로 문구만 새로 받아 다시 그린다(영상·캡션·meta가 바뀐다)."""
    env = Env(tmp_path, shorts=("short-1",))
    folder = env.run()[0]
    before = (folder / "reel.mp4").read_bytes()
    segments = json.loads((folder / "segments.json").read_text(encoding="utf-8"))
    fixed = {**GOOD, "hook": "새벽 캠핑에서 해돋이를 봐요", "outro": ["10분 원본이 18초 숏폼이 됐어요", "CutPick 써 보세요"]}
    run = FakeRun(fixed)

    def reel(source, spans, out, title, credit, **kw):
        env.reels.append({"title": title, "segments": json.loads(spans.read_text(encoding="utf-8")), **kw})
        out.write_bytes(b"new reel")
        return out

    beforeafter.rework(folder, ["첫 2초가 약하다"], run, voice_loader=lambda: None, lock=contextlib.nullcontext, reel=reel,
                       music=env.music)
    sent = run.claude[0][1]["input"]
    assert "첫 2초가 약하다" in sent and "조용한 캠핑과 해돋이 산행이에요" in sent
    assert env.reels[-1]["title"] == fixed["hook"] and env.reels[-1]["segments"] == segments
    assert (folder / "reel.mp4").read_bytes() == b"new reel" != before
    meta = reelqueue._meta(folder)
    assert meta["copy"] == {"hook": fixed["hook"], "outro": fixed["outro"]} and meta["reworks"] == 1
    assert meta["notes"] == ["첫 2초가 약하다"] and meta["blurb"] == fixed["blurb"]
    assert meta["timeline"][0]["text"] == fixed["hook"]
    assert (folder / "caption.txt").read_text(encoding="utf-8").startswith(
        f"{fixed['hook']}\n\n{fixed['blurb']}\n\n원본 10분 → 숏폼 18초")
    assert not (folder.parent.parent / "beforeafter-work" / f"rework-{folder.name}").exists()


def test_rework_without_notes_keeps_copy_and_skips_claude(tmp_path):
    env = Env(tmp_path, shorts=("short-1",))
    folder = env.run()[0]
    run = FakeRun()
    beforeafter.rework(folder, [], run, voice_loader=lambda: None, lock=contextlib.nullcontext, reel=env.reel,
                       music=env.music)
    assert run.claude == [] and reelqueue._meta(folder)["copy"]["hook"] == "조용한 캠핑과 해돋이 산행이에요"


@pytest.mark.parametrize("meta", [{"label": "x"}, {"label": "x", "render": {"cuts": "edl.json"}}])
def test_rework_refuses_old_items(tmp_path, meta):
    """render 스펙이 없거나 구간이 없는 예전 구성(2026-12-18 전 맞대기 편)은 다시 만들 수 없다."""
    reel = tmp_path / "r.mp4"
    reel.write_bytes(b"x")
    folder = reelqueue.add(tmp_path / "out", "silent-camping", "a", reel, "c", meta)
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
    seen = []
    monkeypatch.setattr(beforeafter, "run_claude", lambda p, s, run=None: (seen.append(p), {"blurb": "노을이 예뻐요."})[1])
    assert beforeafter.write_blurb("c", "서울 남산의 낮과 밤이에요") == "노을이 예뻐요."
    assert "서울 남산의 낮과 밤이에요" in seen[0] and "편집 과정" in beforeafter.SYSTEM
    # 출처는 영상 끝에만, 숫자는 EDL 사실과 대조할 수 없어 넣지 않는다
    for bad in ("가" * 81, "#태그 좋아요", "@누구 좋아요", "드론 4K 영상이에요.", "영상 출처는 C예요."):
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


def test_make_reel_passes_segments_title_outro_and_voices(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(beforeafter.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    beforeafter.make_reel(tmp_path / "s.mp4", tmp_path / "g.json", tmp_path / "o" / "r.mp4", "한 줄", CREDIT,
                          outro=["큰 줄", "작은 줄"], voices=[(tmp_path / "v0.wav", 0.15)], outro_seconds=3.3)
    cmd = calls[0]
    assert cmd[cmd.index("--segments") + 1] == str(tmp_path / "g.json") and cmd[cmd.index("--title") + 1] == "한 줄"
    assert cmd[cmd.index("--credit") + 1] == beforeafter.end_credit(CREDIT)  # CC BY 표기는 영상 끝에
    assert cmd[cmd.index("--outro") + 1:cmd.index("--outro") + 3] == ["큰 줄", "작은 줄"]
    assert cmd[cmd.index("--voice") + 1:cmd.index("--voice") + 3] == [str(tmp_path / "v0.wav"), "0.150"]
    assert cmd[cmd.index("--outro-seconds") + 1] == "3.30" and "--music" not in cmd
    beforeafter.make_reel(tmp_path / "s.mp4", tmp_path / "g.json", tmp_path / "r.mp4", "한 줄", CREDIT,
                          music=(tmp_path / "projector-screen.mp3", 6.0))
    cmd = calls[1]
    assert cmd[cmd.index("--music") + 1:cmd.index("--music") + 3] == [str(tmp_path / "projector-screen.mp3"), "6.000"]
    # CC0라 의무는 없지만 끝 크레딧에 음악 한 줄(예전 캡션 🎵 줄처럼). 피드 캡션에는 넣지 않는다
    assert cmd[cmd.index("--credit") + 1] == beforeafter.end_credit(CREDIT) + "\n음악: HoliznaCC0, Projector Screen · CC0"
