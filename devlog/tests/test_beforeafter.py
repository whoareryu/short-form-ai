import contextlib
import json
import subprocess
from pathlib import Path

import pytest

from devlog import beforeafter, reelqueue
from devlog.tests.test_promoreel import FakeRun
from llm.claude_cli import LlmError, LlmOutputError
from studio.wording import line_problems



def test_label_rounds_minutes_and_seconds():
    assert beforeafter.label(600, 34.6) == "원본 10분 → 숏폼 35초"
    assert beforeafter.label(20, 12.2) == "원본 1분 → 숏폼 12초"


CREDIT = "A, B · youtu.be/x · CC BY 3.0"


def test_caption_layout():
    """피드 캡션에는 원본 출처 줄을 넣지 않는다(CC BY 표기는 영상 끝, 사용자 결정 2026-12-17)."""
    assert beforeafter.caption("원본 10분 → 숏폼 35초", "노을만 골랐어요.") == (
        "원본 10분 → 숏폼 35초 ✂️\n\n"
        "노을만 골랐어요.\n\n"
        "긴 영상 한 편 넣으면 숏폼이 나오는 CutPick을 혼자 만들고 있어요.\n"
        "매일 개발 일지는 @cutpick.devlog\n\n"
        "#CutPick #개발일지 #숏폼편집 #영상편집자동화 #자동편집\n")
    assert "🎵" not in beforeafter.caption("x", "")  # 배경음악을 넣지 않는다


def test_end_credit_has_creator_title_url_license_and_edit_note():
    assert beforeafter.end_credit(CREDIT) == "원본: A, B\nyoutu.be/x · CC BY 3.0 · CutPick으로 편집됨"
    from devlog.sources import SOURCE_CREDITS
    for credit in SOURCE_CREDITS.values():  # 제목에 " · "가 없어 세 조각으로 나뉜다
        who, rest = beforeafter.end_credit(credit).split("\n")
        assert who.startswith("원본: ") and "youtu.be/" in rest and "CC BY 3.0" in rest and rest.endswith("편집됨")


def test_caption_without_blurb():
    text = beforeafter.caption("원본 10분 → 숏폼 35초", "")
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
                                 voice_loader=voice_loader, lock=contextlib.nullcontext, stats=self.stats, **kw)

    def stats(self, source, start, end):
        """가짜 프레임 통계: 20~23초 장면(셋째)만 움직임이 크다."""
        move = 30.0 if start == 20.0 else 1.0
        return [{"YAVG": 100.0, "SATAVG": 20.0, "YDIF": 0.0}] + [{"YAVG": 100.0, "SATAVG": 20.0, "YDIF": move}] * 5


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
    assert meta["copy"]["hook"] == "10분 캠핑 영상에서 건진 장면이에요" and meta["narration"] == []
    # timeline text는 화면 글자만(OCR 대조), 화면 설명은 screen에
    assert [t["text"] for t in meta["timeline"]][:2] == ["10분 캠핑 영상에서 건진 장면이에요", "좋은 장면만 골라 이었어요"]
    assert meta["timeline"][0]["screen"] == "원본 빨리 훑기"
    assert "원본 영상" not in (made[0] / "caption.txt").read_text(encoding="utf-8")
    assert env.reels[0]["credit"] == beforeafter.SOURCE_CREDITS["silent-camping"]
    assert env.reels[0]["voices"] == [] and env.reels[0]["cuts"] is None and env.reels[0]["strong"] is None
    assert meta["render"]["source"].endswith("silent-camping.mp4") and meta["blurb"] == "한 줄"


def test_build_voices_hook_pick_and_outro(tmp_path):
    """릴스 목소리가 첫 화면 훅, 숏폼 첫머리의 고른 장면 수, 숏폼 1/3·2/3 지점 장면이 바뀐 직후 장면을 짚는 두 줄,
    마무리 카드 큰 줄을 읽는다(긴 무음이 없게). 훅이 끝나야 숏폼으로 넘어간다. 0초에는 가장 센 장면을 보인다."""
    env = Env(tmp_path, shorts=("short-1",))
    env.edl = {"short-1": 9}
    voice = FakeVoice()
    made = env.run(voice_loader=lambda: voice)
    call = env.reels[0]
    assert voice.said == ["10분 캠핑 영상에서 건진 장면이에요", "아홉 장면만 골라 이었어요", "장면마다 3초씩 잘랐어요",
                          "원본 앞쪽에서 골랐어요", "긴 영상 하나만 올리세요"]
    # 훅 2초 + 앞 0.15 + 여유 0.4 = 2.55 → 최소 2.6초, 마무리 0.9 + 2 + 0.4 = 3.3초
    assert call["intro"] == 2.6 and call["outro_seconds"] == 3.3
    # 장면 시작 0,3,…,24초 가운데 10초·20초에 가까운 9초·21초 장면이 뜬 0.3초 뒤
    assert [round(at, 3) for _, at in call["voices"]] == [0.15, 3.0, 11.9, 23.9, 33.5]
    assert call["cuts"].name == "short-1.json" and call["pick"] == "아홉 장면만 골라 이었어요"
    assert call["label"] == "10분 캠핑 영상에서 건진 장면이에요" and call["strong"] == (20.0, 23.0)
    meta = reelqueue._meta(made[0])
    assert meta["audio"]["voice"]["style"] == "M1" and meta["narration"] == voice.said
    assert [c["at"] for c in meta["audio"]["sfx"]] == [0.0, 2.0, 2.6, 32.6, 33.0]  # 2초에 맞대기로 넘어가는 whoosh
    assert meta["render"]["cut_count"] == 9 and meta["render"]["strong"] == {"start": 20.0, "end": 23.0}
    assert [t["from"] for t in meta["timeline"]] == [0.0, 2.6, 11.6, 23.6, 32.6]
    assert meta["timeline"][0] == {"from": 0.0, "to": 2.6, "text": "10분 캠핑 영상에서 건진 장면이에요",
                                   "screen": "위 원본 빨리 훑기 · 아래 숏폼 장면"}
    # rework가 쓸 EDL은 대기열 폴더에 복사해 둔다
    assert meta["render"]["cuts"] == "edl.json"
    assert json.loads((made[0] / "edl.json").read_text(encoding="utf-8")) == json.loads(call["cuts"].read_text("utf-8"))
    # 가운데 음성이 나오는 장면부터 위 테이프도 그 줄(장면 시작, 숏폼 안 초)
    assert meta["timeline"][2]["text"] == "장면마다 3초씩 잘랐어요"
    assert call["changes"] == [("장면마다 3초씩 잘랐어요", 9.0), ("원본 앞쪽에서 골랐어요", 21.0)]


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
    assert beforeafter.default_copy(277, 27, "드론", [])["hook"].startswith("4분 드론 영상")


def _cuts(n, length=3.0, gap=10.0):
    return [{"start": gap * k, "end": gap * k + length} for k in range(n)]


def test_default_copy_passes_wording_rules():
    for args in ((276.5, 27.0, "드론", _cuts(9)), (211.0, 27.0, "꽃", _cuts(12, 2.5, 5)), (600.0, 35.0, None, []),
                 (600.0, 35.0, "꽃", _cuts(25, 1.4, 1.5))):
        copy = beforeafter.default_copy(*args)
        facts = {"source_minutes": beforeafter.minutes_of(args[0]), "short_seconds": args[1], "cuts": len(args[3]),
                 "scene_facts": beforeafter.scene_facts(args[3], args[0])}
        problems = beforeafter.copy_problems({**copy, "blurb": "꽃만 골랐어요."}, facts)
        assert problems == []
        for line in copy["mid"]:
            assert line_problems(line, "mid", max_len=24) == []
    assert beforeafter.default_copy(276.5, 27.0, "드론", _cuts(9))["hook"] == "4분 드론 영상에서 건진 장면이에요"


def test_mid_lines_state_only_edl_facts():
    # _cuts(9): 0~83초. 훑은 구간 0~120초면 앞 1/3(40초 전)과 뒤 1/3(80초 뒤)에 모두 장면이 있다
    assert beforeafter.mid_lines(_cuts(9), (0.0, 120.0)) == ["장면마다 3초씩 잘랐어요", "원본 앞뒤에서 골랐어요"]
    assert beforeafter.mid_lines(_cuts(9), (0.0, 150.0))[1] == "원본 여러 곳에서 골랐어요"  # 뒤 1/3(100초 뒤)은 비었다
    mixed = [{"start": 0.0, "end": 2.0}, {"start": 30.0, "end": 34.0}]
    assert beforeafter.mid_lines(mixed, (0.0, 247.0)) == ["장면은 2초에서 4초 길이예요", "원본 앞쪽에서 골랐어요"]
    assert beforeafter.mid_lines([], (0.0, 247.0)) == []


def test_where_picked_matches_cut_positions():
    """앞쪽만 써도 '앞뒤를 고루'라고 하지 않는다(QA 2026-12-17)."""
    at = beforeafter.where_picked
    scan = (15.0, 262.0)  # 가운데 138.5초, 앞 1/3은 97.3초 전, 뒤 1/3은 179.7초 뒤
    assert at([{"start": 20.0, "end": 23.0}, {"start": 120.0, "end": 123.0}], scan) == "원본 앞쪽에서 골랐어요"
    assert at([{"start": 150.0, "end": 153.0}, {"start": 250.0, "end": 253.0}], scan) == "원본 뒤쪽에서 골랐어요"
    assert at([{"start": 20.0, "end": 23.0}, {"start": 250.0, "end": 253.0}], scan) == "원본 앞뒤에서 골랐어요"
    assert at([{"start": 120.0, "end": 123.0}, {"start": 150.0, "end": 153.0}], scan) == "원본 여러 곳에서 골랐어요"
    assert at([{"start": 130.0, "end": 145.0}], scan) == "원본 한 구간에서 골랐어요"


def test_timing_drops_mid_line_that_would_overlap_or_run_past_the_short():
    copy = {"hook": "h", "pick": "p", "mid": ["a", "b"], "outro": ["o", "s"]}
    cuts = [{"start": 0.0, "end": 1.0}, {"start": 5.0, "end": 6.0}, {"start": 9.0, "end": 19.0}]
    # 숏폼 12초, 장면 시작 0·1·2초: 1/3 지점(4초)·2/3 지점(8초) 모두 2초 장면. 둘째 pick(2.6+0.4=3.0초, 2초)과 겹친다
    _, _, plan = beforeafter.timing(copy, 12.0, lambda t: 2.0, cuts)
    assert [t for t, _ in plan] == ["h", "p", "o"]


def test_strength_prefers_motion_and_change():
    still = [{"YAVG": 100.0, "SATAVG": 20.0, "YDIF": 0.5}] * 10
    moving = [{"YAVG": 100.0 + k, "SATAVG": 20.0 + 2 * k, "YDIF": 6.0} for k in range(10)]
    assert beforeafter.strength(moving) > beforeafter.strength(still) > 0
    assert beforeafter.strength(still[:1]) == 0.0


def test_strongest_picks_highest_score_first_on_tie():
    cuts = _cuts(3)
    rows = {0.0: 1.0, 10.0: 5.0, 20.0: 5.0}
    picked = beforeafter.strongest(Path("v"), cuts, lambda src, a, b: [{"YDIF": 0}, {"YDIF": rows[a]}])
    assert picked == cuts[1]
    assert beforeafter.strongest(Path("v"), [], lambda *a: pytest.fail("부르면 안 된다")) is None


def test_frame_stats_parses_signalstats(tmp_path):
    out = ("frame:0    pts:0    pts_time:0\nlavfi.signalstats.YAVG=97.6\nlavfi.signalstats.SATAVG=22.8\n"
           "lavfi.signalstats.YDIF=0\nframe:1    pts:1    pts_time:0.04\nlavfi.signalstats.YAVG=98\n"
           "lavfi.signalstats.SATAVG=23\nlavfi.signalstats.YDIF=4.5\n")
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    rows = beforeafter.frame_stats(tmp_path / "s.mp4", 20.0, 23.0, run)
    assert rows == [{"YAVG": 97.6, "SATAVG": 22.8, "YDIF": 0.0}, {"YAVG": 98.0, "SATAVG": 23.0, "YDIF": 4.5}]
    assert calls[0][calls[0].index("-ss") + 1] == "20.000" and calls[0][calls[0].index("-t") + 1] == "3.000"


def test_frame_stats_with_real_ffmpeg(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=2:r=10",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    rows = beforeafter.frame_stats(video, 0.5, 1.5)
    assert 8 <= len(rows) <= 12 and all({"YAVG", "SATAVG", "YDIF"} <= set(r) for r in rows)
    assert beforeafter.strength(rows) > 0


GOOD = {"hook": "4분 드론 영상, 27초로 줄였어요", "pick": "산 능선만 아홉 번 골랐어요",
        "outro": ["긴 영상은 그냥 올리세요", "숏폼은 CutPick이 잘라 줘요"], "blurb": "드론 영상에서 능선만 남겼어요."}
FACTS = {"source_minutes": 4, "short_seconds": 27, "cuts": 9, "scene_facts": {"cut_seconds": [2.6, 3.0, 3.4]}}


def test_copy_problems_catch_rules_and_changed_facts():
    def problems(**change):
        return beforeafter.copy_problems({**GOOD, **change}, FACTS)

    assert problems() == []
    assert problems(hook="드론 영상, 어디를 남겼을까요?") == []  # 숫자는 없어도 된다
    assert any("4분" in p for p in problems(hook="5분 드론 영상, 27초로 줄였어요"))
    assert any("27초" in p for p in problems(hook="4분 드론 영상, 20초로 줄였어요"))
    assert any("서술어" in p for p in problems(pick="능선 아홉 장면"))
    assert any("blurb" in p for p in problems(blurb="#태그 좋아요"))
    assert beforeafter.copy_problems({"hook": "x"}, FACTS)[0].startswith("형식")


def test_copy_problems_check_every_number_against_edl_facts():
    """hook만이 아니라 pick·outro·blurb의 숫자도 EDL 사실(장면 수, 장면 길이 범위, 원본 분, 숏폼 초)과 맞아야 한다."""
    def problems(**change):
        return beforeafter.copy_problems({**GOOD, **change}, FACTS)

    assert problems(pick="아홉 장면만 골라 이었어요") == [] and problems(pick="9개 장면만 골라 이었어요") == []
    assert problems(pick="장면마다 3초씩 잘랐어요") == []  # 장면 길이 범위(2.6~3.4초) 안
    assert any("pick: 고른 장면은 9개" in p for p in problems(pick="다섯 장면만 골라 이었어요"))
    assert any("pick: 고른 장면은 9개" in p for p in problems(pick="열두 장면만 골라 이었어요"))
    assert any("outro 작은 줄: 숏폼은 27초" in p for p in problems(outro=["긴 영상은 그냥 올리세요", "10초면 CutPick이 잘라 줘요"]))
    assert any("outro 큰 줄: 원본은 4분" in p for p in problems(outro=["10분 영상도 올리세요", "숏폼은 CutPick이 잘라 줘요"]))
    assert any("blurb: 고른 장면은 9개" in p for p in problems(blurb="드론 영상에서 12장면을 남겼어요."))
    assert any("blurb: 숫자는" in p for p in problems(blurb="4K 드론 영상에서 능선만 남겼어요."))
    assert any("장면 수를 확인할 수 없다" in p
               for p in beforeafter.copy_problems({**GOOD, "pick": "아홉 장면만 골라 이었어요"}, {**FACTS, "cuts": None}))


def test_write_copy_asks_again_then_gives_up():
    bad = {**GOOD, "hook": "놀라운 드론 영상"}
    run = FakeRun(bad, GOOD)
    facts = FACTS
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
    meta_before = reelqueue._meta(folder)
    fixed = {**GOOD, "hook": "10분 캠핑 영상, 30초로 줄였어요"}
    run = FakeRun(fixed)

    def reel(source, short, out, label, credit, **kw):
        env.reels.append({"label": label, **kw})
        out.write_bytes(b"new reel")
        return out

    beforeafter.rework(folder, ["첫 2초가 약하다"], run, voice_loader=FakeVoice, lock=contextlib.nullcontext, reel=reel)
    assert "첫 2초가 약하다" in run.claude[0][1]["input"] and "아홉 장면만" in run.claude[0][1]["input"]
    # 장면은 대기열 폴더에 복사한 EDL로, 가운데 음성은 EDL로 고정한 그대로
    assert env.reels[-1]["label"] == fixed["hook"] and env.reels[-1]["cuts"] == folder / "edl.json"
    assert meta_before["copy"]["mid"] == ["장면마다 3초씩 잘랐어요", "원본 앞쪽에서 골랐어요"]
    assert (folder / "reel.mp4").read_bytes() == b"new reel" != before
    meta = reelqueue._meta(folder)
    assert meta["copy"]["hook"] == fixed["hook"] and meta["reworks"] == 1 and meta["notes"] == ["첫 2초가 약하다"]
    assert meta["copy"]["mid"] == meta_before["copy"]["mid"] and "mid" not in run.claude[0][1]["input"].split("previous")[0]
    assert meta["narration"][0] == fixed["hook"] and meta["blurb"] == fixed["blurb"]
    assert (folder / "caption.txt").read_text(encoding="utf-8").startswith(f"원본 10분 → 숏폼 30초 ✂️\n\n{fixed['blurb']}")
    assert not (folder.parent.parent / "beforeafter-work" / f"rework-{folder.name}").exists()


def test_rework_without_notes_keeps_copy_and_skips_claude(tmp_path):
    env = Env(tmp_path, shorts=("short-1",))
    folder = env.run()[0]
    run = FakeRun()
    beforeafter.rework(folder, [], run, voice_loader=lambda: None, lock=contextlib.nullcontext, reel=env.reel)
    assert run.claude == [] and reelqueue._meta(folder)["copy"]["hook"] == "10분 캠핑 영상에서 건진 장면이에요"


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


def test_make_reel_mutes_short_audio(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(beforeafter.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    beforeafter.make_reel(tmp_path / "s.mp4", tmp_path / "c.mp4", tmp_path / "o" / "r.mp4", "원본 10분", CREDIT)
    assert len(calls) == 1 and "--mute-short" in calls[0] and "--music" not in calls[0]
    assert calls[0][calls[0].index("--credit") + 1] == beforeafter.end_credit(CREDIT)  # CC BY 표기는 영상 끝에
    assert "--voice" not in calls[0] and "--cuts" not in calls[0]


def test_make_reel_passes_cuts_voices_and_lengths(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(beforeafter.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    beforeafter.make_reel(tmp_path / "s.mp4", tmp_path / "c.mp4", tmp_path / "r.mp4", "훅", CREDIT, cuts=tmp_path / "e.json",
                          pick="고른 말", outro=["큰 줄", "작은 줄"], voices=[(tmp_path / "v0.wav", 0.15)],
                          intro=2.6, outro_seconds=3.3, scan=(15.0, 262.0), changes=[("둘째 줄", 9.0)])
    cmd = calls[0]
    assert cmd[cmd.index("--cuts") + 1] == str(tmp_path / "e.json") and cmd[cmd.index("--pick-label") + 1] == "고른 말"
    assert cmd[cmd.index("--outro") + 1:cmd.index("--outro") + 3] == ["큰 줄", "작은 줄"]
    assert cmd[cmd.index("--voice") + 1:cmd.index("--voice") + 3] == [str(tmp_path / "v0.wav"), "0.150"]
    assert cmd[cmd.index("--intro") + 1] == "2.60" and cmd[cmd.index("--outro-seconds") + 1] == "3.30"
    assert cmd[cmd.index("--scan") + 1:cmd.index("--scan") + 3] == ["15.00", "262.00"]
    assert cmd[cmd.index("--pick-change") + 1:cmd.index("--pick-change") + 3] == ["둘째 줄", "9.000"]
