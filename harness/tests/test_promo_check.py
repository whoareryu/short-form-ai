"""홍보 영상 검사 테스트. 받아쓰기는 가짜로 넣고, 길이·박자는 실제 FFmpeg로 만든 짧은 파일로 본다."""

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from harness.checks import promo_check as pc

STORYBOARD = {
    "hook_title": "퇴근길 쉬어갈래요",
    "scenes": [
        {"photo": 1, "motion": "zoom_in", "caption": "군밤 라떼 어때요", "caption_at": "bottom", "seconds": 2.0},
        {"photo": 2, "motion": "pan_up", "caption": "부드러운 한 잔", "caption_at": "top", "seconds": 2.0},
        {"photo": 1, "motion": "static", "caption": "포근한 겨울 맛", "caption_at": "bottom", "seconds": 2.0},
    ],
    "end_card": {"title": "CutPick", "cta": "지금 만들어 보세요", "seconds": 2.5},
    "music": "calm",
}
# 시간표: 훅 0~1.5(훅 문구를 읽는다), 장면1 0~3.5(문구 1.5초), 장면2 3.5~5.5, 장면3 5.5~7.5, 끝 카드 7.5~10.0
BEATS = {"song": "fake.mp3", "bpm": 120.0, "beats": [k * 0.5 for k in range(21)]}


def say(text: str, start: float, end: float) -> list[pc.Word]:
    """문장을 낱말로 나눠 구간 안에 고르게 놓는다."""
    parts = text.split()
    step = (end - start) / len(parts)
    return [pc.Word(start + k * step, start + (k + 1) * step, p) for k, p in enumerate(parts)]


def good_words() -> list[pc.Word]:
    return (say("퇴근길 쉬어갈래요", 0.1, 1.0) + say("군밤 라떼 어때요", 1.4, 3.5) + say("부드러운 한 잔", 3.7, 5.5)
            + say("포근한 겨울 맛", 5.7, 7.5) + say("컷픽, 지금 만들어 보세요", 7.7, 9.8))


def test_voiced_hook_passes_but_late_line_fails_sync():
    # 훅을 음성으로 읽고 문장 사이가 촘촘하면 나머지는 통과하지만, 장면2 문장을 자막(3.5초)보다 0.7초 늦게 읽는다
    words = (say("퇴근길 쉬어갈래요", 0.1, 1.0) + say("군밤 라떼 어때요", 1.6, 3.4) + say("부드러운 한 잔", 4.2, 5.4)
             + say("포근한 겨울 맛", 5.6, 7.5) + say("컷픽, 지금 만들어 보세요", 7.6, 9.8))
    result = pc.evaluate(STORYBOARD, words, 10.0, BEATS)
    m = result["metrics"]
    assert m["hook_voiced"]["value"] is True
    assert m["line_match"]["value"] == 0.0
    assert m["line_match"]["hook_in_plan"] is True and m["line_match"]["note"] is None
    assert m["line_match"]["lines"][0]["text"] == "퇴근길 쉬어갈래요"  # 훅 문구도 문장으로 비교한다
    assert m["cta_brand"]["value"] is True  # '컷픽'을 CutPick으로 친다
    assert m["max_gap"]["passed"] and m["total_seconds"]["passed"]
    assert [r["shown_at"] for r in m["sync_offset"]["lines"]] == [0.0, 1.5, 3.5, 5.5, 7.5]
    assert m["sync_offset"]["lines"][2]["offset"] == pytest.approx(0.7) and not m["sync_offset"]["passed"]
    assert result["failed"] == ["sync_offset"]


def test_current_style_video_fails():
    # 훅을 읽지 않고 첫 문장부터, 문장 사이 2초 무음, 숫자를 다르게 읽음, 끝에 브랜드 없음
    sb = json.loads(json.dumps(STORYBOARD))
    sb["scenes"][1]["caption"] = "3가지 맛"
    sb["end_card"]["title"] = "노을머뭄"
    words = (say("군밤 라떼 어때요", 0.2, 1.3) + say("세 가지 맛", 3.7, 4.5) + say("포근한 겨울 맛", 5.7, 6.5)
             + say("노을머뭄, 지금 만들어 보세요", 7.7, 9.0))
    result = pc.evaluate(sb, words, 22.7, BEATS)
    m = result["metrics"]
    assert m["hook_voiced"]["value"] is False
    assert m["line_match"]["lines"][2]["cer"] > 0.15 and not m["line_match"]["passed"]
    assert m["max_gap"]["value"] == pytest.approx(2.4) and m["max_gap"]["between"] == [1.3, 3.7]
    assert not m["sync_offset"]["passed"]  # 훅 문구를 읽지 않아 훅 줄을 재지 못한다
    assert m["cta_brand"]["value"] is False
    assert not m["total_seconds"]["passed"]
    assert set(result["failed"]) == {"hook_voiced", "line_match", "max_gap", "sync_offset", "cta_brand",
                                     "total_seconds"}


def test_speech_spans_correct_whisper_times():
    # whisper가 단어를 무음 쪽으로 늘려 적어도 음성 구간(VAD)으로 시작·공백을 잰다. 단어와 안 겹치는 구간(음악)은 뺀다
    words = (say("퇴근길 쉬어갈래요", 0.0, 1.3) + say("군밤 라떼 어때요", 1.3, 3.4) + say("부드러운 한 잔", 3.5, 5.5)
             + say("포근한 겨울 맛", 5.6, 7.5) + say("노을머뭄, 지금 만들어 보세요", 7.6, 9.8))
    speech = [(0.1, 0.12), (0.15, 1.0), (1.6, 2.4), (3.9, 5.0), (6.0, 7.0), (8.1, 9.5)]
    m = pc.evaluate(STORYBOARD, words, 10.0, BEATS, speech=speech)["metrics"]
    assert m["hook_voiced"]["first_voice_start"] == 0.1  # 0.1~0.12는 첫 단어 구간과 겹쳐 남는다
    assert [r["voice_start"] for r in m["sync_offset"]["lines"]] == [0.1, 1.6, 3.9, 6.0, 8.1]
    assert m["sync_offset"]["value"] == 0.6 and not m["sync_offset"]["passed"]
    assert m["max_gap"]["value"] == 1.5 and m["max_gap"]["between"] == [2.4, 3.9]
    music_only = pc.evaluate(STORYBOARD, words, 10.0, BEATS, speech=[(20.0, 21.0)])["metrics"]
    assert music_only["max_gap"]["value"] == pytest.approx(0.1)  # 겹치는 구간이 없으면 단어 시각으로


def tight_words(late: float = 0.0) -> list[pc.Word]:
    """음성에 맞춘 시간표처럼 문장 사이 무음이 0.25초. late만큼 장면2 문장을 늦게 읽는다."""
    return (say("퇴근길 쉬어갈래요", 0.05, 1.3) + say("군밤 라떼 어때요", 1.55, 3.3)
            + say("부드러운 한 잔", 3.55 + late, 5.3) + say("포근한 겨울 맛", 5.55, 7.3)
            + say("컷픽, 지금 만들어 보세요", 7.55, 9.8))


def test_merged_speech_span_uses_word_times():
    # VAD가 짧은 무음을 건너 장면1·2 문장을 한 구간(1.6~5.3)으로 합쳤다. 그 구간 시작(1.6)을 장면2 시작으로 재면
    # 1.9초 어긋난 것으로 나온다. 앞 문장과 이어진 구간이면 받아쓴 단어 시각을 쓴다
    speech = [(0.1, 1.3), (1.6, 5.3), (5.6, 7.3), (7.6, 9.8)]
    m = pc.evaluate(STORYBOARD, tight_words(), 10.0, BEATS, speech=speech)["metrics"]
    # 합쳐진 구간에 든 장면2만 단어 시각(3.55), 나머지는 앞 문장 끝 뒤에 시작하는 구간 시작
    assert [r["voice_start"] for r in m["sync_offset"]["lines"]] == [0.1, 1.6, 3.55, 5.6, 7.6]
    assert m["sync_offset"]["value"] == pytest.approx(0.1) and m["sync_offset"]["passed"]


def test_separate_speech_spans_still_correct_whisper_times():
    # 문장마다 따로 잡힌 구간(무음이 SNAP보다 길다)은 지금처럼 음성 구간 시작으로 바로잡는다
    words = (say("퇴근길 쉬어갈래요", 0.0, 1.0) + say("군밤 라떼 어때요", 1.4, 3.0) + say("부드러운 한 잔", 3.4, 5.0)
             + say("포근한 겨울 맛", 5.4, 7.0) + say("컷픽, 지금 만들어 보세요", 7.4, 9.8))
    speech = [(0.1, 1.0), (1.6, 3.0), (3.6, 5.0), (5.6, 7.0), (7.6, 9.8)]
    m = pc.evaluate(STORYBOARD, words, 10.0, BEATS, speech=speech)["metrics"]
    assert [r["voice_start"] for r in m["sync_offset"]["lines"]] == [0.1, 1.6, 3.6, 5.6, 7.6]


@pytest.mark.parametrize("speech", [
    [(0.1, 1.3), (1.6, 5.3), (5.6, 7.3), (7.6, 9.8)],  # 장면1·2가 한 구간으로 합쳐짐 → 단어 시각
    [(0.1, 1.3), (1.6, 3.3), (4.05, 5.3), (5.6, 7.3), (7.6, 9.8)],  # 따로 잡힘 → 음성 구간 시각
])
def test_half_second_late_line_still_fails_sync(speech):
    # 일부러 장면2 문장을 자막(3.5초)보다 0.5초 늦게 읽으면 어느 경우든 sync_offset 0.3을 넘어 실패해야 한다
    m = pc.evaluate(STORYBOARD, tight_words(late=0.5), 10.0, BEATS, speech=speech)["metrics"]
    assert m["sync_offset"]["lines"][2]["offset"] >= 0.5 and not m["sync_offset"]["passed"]
    assert m["sync_offset"]["threshold"] == 0.3


def glued_words() -> list[pc.Word]:
    """C4처럼 whisper가 장면3 첫 단어를 앞 단어 끝(5.0)에 붙여 적은 경우. 실제 소리는 음성 구간에 있다."""
    return (say("퇴근길 쉬어갈래요", 0.05, 1.3) + say("군밤 라떼 어때요", 1.55, 3.3) + say("부드러운 한 잔", 3.55, 5.0)
            + say("포근한 겨울 맛", 5.0, 7.3) + say("컷픽, 지금 만들어 보세요", 7.55, 9.8))


def test_glued_word_uses_own_speech_span():
    # 앞 문장 구간(3.6~5.25)이 단어 시작(5.0) ±SNAP 안에 닿아도 앞 문장 것이다. 앞 문장 끝 뒤에 시작하는 구간(5.6)을 쓴다
    speech = [(0.1, 1.3), (1.6, 3.3), (3.6, 5.25), (5.6, 7.3), (7.6, 9.8)]
    m = pc.evaluate(STORYBOARD, glued_words(), 10.0, BEATS, speech=speech)["metrics"]
    assert m["sync_offset"]["lines"][3]["voice_start"] == 5.6
    assert m["sync_offset"]["value"] == pytest.approx(0.1) and m["sync_offset"]["passed"]


def test_glued_word_half_second_late_still_fails():
    # 같은 경우에 장면3 소리가 자막(5.5)보다 0.5초 늦게(6.0) 시작하면 실패해야 한다
    speech = [(0.1, 1.3), (1.6, 3.3), (3.6, 5.25), (6.0, 7.3), (7.6, 9.8)]
    m = pc.evaluate(STORYBOARD, glued_words(), 10.0, BEATS, speech=speech)["metrics"]
    assert m["sync_offset"]["lines"][3]["offset"] == pytest.approx(0.5) and not m["sync_offset"]["passed"]
    assert m["sync_offset"]["threshold"] == 0.3


def test_missing_line_and_missing_beats_fail():
    words = say("퇴근길 쉬어갈래요", 0.1, 1.0) + say("군밤 라떼 어때요", 1.2, 3.5)
    result = pc.evaluate(STORYBOARD, words, 10.0, {"error": "곡 파일이 없다"})
    m = result["metrics"]
    assert m["line_match"]["value"] == 1.0
    assert m["sync_offset"]["value"] is None and not m["sync_offset"]["passed"]  # 못 들은 문장은 실패
    assert m["cut_beat_offset"]["value"] is None and not m["cut_beat_offset"]["passed"]


def test_empty_transcript_fails_all_voice_metrics():
    result = pc.evaluate(STORYBOARD, [], 10.0, BEATS)
    assert {"line_match", "hook_voiced", "max_gap", "sync_offset", "cta_brand"} <= set(result["failed"])


def test_cue_diagnostics_use_promo_overlay_times():
    result = pc.evaluate(STORYBOARD, good_words(), 10.0, BEATS)
    cues = result["diagnostics"]["cues"]
    assert cues[0]["text"] == "퇴근길 쉬어갈래요" and cues[0]["shown_at"] == 0.0 and cues[0]["spoken_at"] == 0.1
    assert cues[1]["shown_at"] == 1.5 and cues[1]["spoken_at"] == 1.4
    assert cues[-1]["text"] == "CutPick. 지금 만들어 보세요." and cues[-1]["shown_at"] == 7.5


def test_cut_times_and_beat_offset():
    assert pc.cut_times(STORYBOARD) == [3.5, 5.5, 7.5]
    m = pc.evaluate(STORYBOARD, good_words(), 10.0, BEATS)["metrics"]["cut_beat_offset"]
    assert m["value"] == 0.0 and m["passed"]
    off = pc.evaluate(STORYBOARD, good_words(), 10.0, BEATS | {"beats": [k * 0.5 + 0.25 for k in range(20)]})
    assert off["metrics"]["cut_beat_offset"]["value"] == 0.25 and not off["metrics"]["cut_beat_offset"]["passed"]


def test_norm_and_cer():
    assert pc.norm("CutPick, 3잔!") == "cutpick3잔"
    assert pc.cer(pc.norm("3잔"), pc.norm("세 잔")) == 0.5
    assert pc.prefix_match("가나다", "가나다라마바") == (0.0, 3)


def test_threshold_override_and_bad_name():
    assert pc._threshold("max_gap=1.5") == ("max_gap", 1.5)
    with pytest.raises(Exception):
        pc._threshold("nope=1")


# 실제 FFmpeg


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def test_probe_seconds_real_video(tmp_path: Path):
    video = tmp_path / "v.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=c=black:s=108x192:r=30:d=2.5", "-f", "lavfi", "-i",
            "sine=frequency=440:duration=2.5", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(video))
    assert pc.probe_seconds(video) == pytest.approx(2.5, abs=0.06)


def test_song_beats_finds_click_track_tempo(tmp_path: Path):
    # 120BPM 클릭(0.5초마다 짧은 소리)을 calm 곡 자리에 두고, 시작 초(6.0) 뒤 박자가 0.5초 격자에 맞는지 본다
    (tmp_path / "projector-screen.mp3").parent.mkdir(exist_ok=True)
    _ffmpeg("-f", "lavfi", "-i", "aevalsrc='if(lt(mod(t\\,0.5)\\,0.03)\\,sin(2*PI*1000*t)\\,0)':s=44100:d=20",
            "-c:a", "libmp3lame", str(tmp_path / "projector-screen.mp3"))
    info = pc.song_beats(STORYBOARD, tmp_path, 10.0)
    assert info["bpm"] == pytest.approx(120, abs=2)
    beats = np.array(info["beats"])
    assert len(beats) >= 15
    assert np.median(np.abs(beats - np.round(beats / 0.5) * 0.5)) < 0.05  # mp3 앞 지연까지 포함한 허용치


def test_song_beats_missing_file(tmp_path: Path):
    assert "error" in pc.song_beats(STORYBOARD, tmp_path, 10.0)


def test_main_writes_json_and_exit_code(tmp_path: Path):
    video = tmp_path / "v.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=c=black:s=108x192:r=30:d=10", "-f", "lavfi", "-i",
            "anullsrc=r=48000:cl=stereo", "-t", "10", "-c:v", "libx264", "-c:a", "aac", str(video))
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"kind": "promo", "storyboard": STORYBOARD}, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out.json"
    code = pc.main([str(video), str(meta), "--json", str(out), "--music-dir", str(tmp_path)],
                   transcriber=lambda _: good_words(), speech_finder=lambda _: [])  # CI에 faster_whisper 없음
    data = json.loads(out.read_text(encoding="utf-8"))
    assert code == 1  # 곡이 없어 박자를 못 잰다
    assert set(data["failed"]) == {"cut_beat_offset"}
    assert data["metrics"]["total_seconds"]["value"] == pytest.approx(10.0, abs=0.06)
    code = pc.main([str(video), str(meta), "--json", str(out), "--music-dir", str(tmp_path),
                    "--threshold", "cut_beat_offset=99"],
                   transcriber=lambda _: good_words(), speech_finder=lambda _: [])  # CI에 faster_whisper 없음
    assert code == 1  # 박자는 재지 못하면 기준과 상관없이 실패


def test_main_measures_voice_track_when_given(tmp_path: Path):
    # --voice가 있으면 받아쓰기·음성 구간을 그 트랙에서 재고 결과에 "voice"라 적는다. 없으면 영상 소리("mix")
    video = tmp_path / "v.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=c=black:s=108x192:r=30:d=10", "-f", "lavfi", "-i",
            "anullsrc=r=48000:cl=stereo", "-t", "10", "-c:v", "libx264", "-c:a", "aac", str(video))
    voice = tmp_path / "voice.wav"
    _ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "10", str(voice))
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"storyboard": STORYBOARD}, ensure_ascii=False), encoding="utf-8")
    heard = []

    def transcriber(late: float):
        return lambda path: heard.append(path) or tight_words(late)

    out = tmp_path / "out.json"
    base = [str(video), str(meta), "--json", str(out), "--music-dir", str(tmp_path)]
    pc.main(base + ["--voice", str(voice)], transcriber=transcriber(0.0), speech_finder=lambda p: heard.append(p) or [])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert heard == [voice, voice] and data["audio"] == "voice"
    assert data["metrics"]["sync_offset"]["passed"]
    # 음성 트랙에서도 장면2 문장을 자막보다 0.5초 늦게 읽으면 실패한다(기준값 그대로)
    pc.main(base + ["--voice", str(voice)], transcriber=transcriber(0.5), speech_finder=lambda _: [])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["audio"] == "voice" and not data["metrics"]["sync_offset"]["passed"]
    assert data["metrics"]["sync_offset"]["lines"][2]["offset"] >= 0.5
    heard.clear()
    pc.main(base, transcriber=transcriber(0.0), speech_finder=lambda _: [])
    assert heard == [video] and json.loads(out.read_text(encoding="utf-8"))["audio"] == "mix"
