import importlib.util
import json
import os
import subprocess
import sys

from PIL import Image

from devlog import ROOT

_spec = importlib.util.spec_from_file_location("demo_reel", ROOT / "devlog/scripts/demo_reel.py")
demo_reel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_reel)


def test_graph_keeps_short_audio_by_default_without_music():
    graph = demo_reel.filter_graph(600.0, 30.0, blur_intro=False, mute_short=False)
    assert "[1:a]" in graph and "[5:a]" not in graph and "amix" not in graph and graph.endswith("[a]")


def test_graph_mute_short_uses_silence_only():
    graph = demo_reel.filter_graph(600.0, 30.0, blur_intro=False, mute_short=True)
    assert "[1:a]" not in graph and "[5:a]" in graph and graph.endswith("[a]")


def test_cues_whoosh_at_both_cuts_and_ding_at_outro():
    assert demo_reel.cues(30.0) == [("pop", 0.0), ("whoosh", 3.0), ("whoosh", 33.0), ("ding", 33.4)]
    assert demo_reel.cues(30.0, 2.6, 3.3) == [("pop", 0.0), ("whoosh", 2.6), ("whoosh", 32.6), ("ding", 33.0)]
    # 가장 센 장면 → 위아래 맞대기 전환에도 whoosh
    assert demo_reel.cues(30.0, 2.6, 3.3, True)[1] == ("whoosh", demo_reel.STRONG_FULL)


def test_strong_scene_fills_first_two_seconds():
    """첫 2초는 가장 센 장면만 화면 가득(맞대기는 그 뒤, codex 지적 2026-12-18)."""
    assert demo_reel.STRONG_FULL >= 2.0


def test_graph_strong_opens_full_then_splits():
    graph = demo_reel.filter_graph(247.0, 27.0, False, True, 3.2, 3.3, [0.15], (900, 20), strong=True)
    assert "[7:v]" in graph and "[8:v]" in graph and "[9:a]" in graph and "[7:a]" not in graph
    assert f"trim=duration={demo_reel.STRONG_FULL}" in graph and f"overlay=0:{demo_reel.HALF}" in graph
    assert "[ifull][iscan]concat=n=2" in graph
    scan = round(3.2 - demo_reel.STRONG_FULL, 6)
    assert f"t/{scan}" in graph  # 재생 막대는 맞대기 동안만 찬다


def test_graph_mixes_voices_at_their_starts_and_moves_playhead():
    graph = demo_reel.filter_graph(600.0, 30.0, False, True, 2.6, 3.3, [0.15, 3.0], (900, 20))
    assert "[7:a]" in graph and "[8:a]" in graph and "adelay=150:all=1" in graph and "adelay=3000:all=1" in graph
    assert "amix=inputs=3" in graph and "[6:v]" in graph and "t/2.6" in graph
    assert "[7:a]" not in demo_reel.filter_graph(600.0, 30.0, False, True)


def test_short_overlays_switch_tape_at_each_change():
    """숏폼 위 테이프 그림: 처음 그림은 첫 바뀜 전까지, 바뀐 그림은 다음 바뀜 전까지, 마지막은 끝까지."""
    graph = demo_reel.filter_graph(247.0, 27.0, False, True, 3.2, 3.3, [0.15, 3.6, 12.2], (900, 20), True,
                                   [9.0, 21.0])
    assert "[sv][3:v]overlay=0:0:enable='lt(t,9.000)'[p0]" in graph
    assert "[p0][12:v]overlay=0:0:enable='between(t,9.000,20.999)'[p1]" in graph  # 음성 9·10·11 뒤 12번 입력
    assert "[p1][13:v]overlay=0:0:enable='gte(t,21.000)'[p2]" in graph and "[p2]format=yuv420p[short]" in graph
    assert "enable" not in demo_reel.short_overlays(9, [])


def test_recut_command_cuts_each_span_full_screen(tmp_path):
    cmd = demo_reel.recut_command(tmp_path / "s.mp4", [{"start": 1.0, "end": 4.0}, {"start": 10.0, "end": 12.5}],
                                  tmp_path / "o.mp4")
    assert cmd.count("-i") == 2 and cmd[cmd.index("-ss") + 1] == "1.000" and "2.500" in cmd
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "crop=1080:1920" in graph and "concat=n=2" in graph and "-an" in cmd


def test_playhead_fills_from_left(tmp_path):
    width, height = demo_reel.playhead(tmp_path / "bar.png")
    with Image.open(tmp_path / "bar.png") as im:
        assert im.size == (2 * width, height)
        assert im.getpixel((0, 5))[3] == 255 and im.getpixel((2 * width - 1, 5))[3] == 0


def _video(path, seconds, size="320x180", audio=True):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:d={seconds}:r=25"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}", "-shortest", "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def _seconds(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(path)], capture_output=True, text=True, check=True).stdout)


def test_script_renders_full_screen_recut_with_voice(tmp_path, fake_sfx_dir):
    """실제 FFmpeg로: 가장 센 장면(10~12초) 화면 가득 → 위아래 맞대기(원본 일부 훑기)로 2.6초 + EDL 두 구간(3초+2초)을
    화면 가득 + 마무리 3.3초, 음성 하나. 가장 센 장면이 첫 화면보다 짧아도 마지막 프레임으로 채운다."""
    source = _video(tmp_path / "src.mp4", 20)
    short = _video(tmp_path / "short.mp4", 4, "108x192")
    voice = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=500:duration=1",
                    str(voice)], check=True)
    edl = tmp_path / "edl.json"
    edl.write_text(json.dumps({"cuts": [{"start": 2.0, "end": 5.0}, {"start": 10.0, "end": 12.0}]}), encoding="utf-8")
    out = tmp_path / "reel.mp4"
    subprocess.run([sys.executable, str(ROOT / "devlog/scripts/demo_reel.py"), str(source), str(short), str(out),
                    "--source-label", "20초 영상, 5초만 남겼어요", "--credit", "원본: 시험", "--cuts", str(edl),
                    "--pick-label", "두 장면만 골라 이었어요", "--intro", "2.6", "--outro-seconds", "3.3",
                    "--voice", str(voice), "0.15", "--scan", "1", "18", "--strong", "10", "12",
                    "--pick-change", "장면마다 2초씩 잘랐어요", "3.0"],
                   check=True, env={**os.environ, "CUTPICK_SFX_DIR": str(fake_sfx_dir)})
    assert abs(_seconds(out) - (2.6 + 5.0 + 3.3)) < 0.15
    info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout.strip()
    assert info == "1080,1920"


def test_long_credit_wraps_inside_screen():
    credit = ("원본: LuciannFilm, Free to use 4k drone footage | Wicklow Mountains, Ireland"
              " · youtu.be/PrltbUtix4g · CC BY")
    lines = demo_reel.wrap(credit, 30, demo_reel.W - 120).split("\n")
    assert len(lines) > 1 and " ".join(lines) == credit
    f = demo_reel.font(30)
    assert all(f.getlength(line) <= demo_reel.W - 120 for line in lines)


def test_short_credit_stays_one_line():
    assert demo_reel.wrap("원본: 짧은 출처 · CC BY", 30, demo_reel.W - 120) == "원본: 짧은 출처 · CC BY"


def test_credit_keeps_given_line_breaks():
    """사용 예처럼 줄바꿈을 넣은 출처는 그 줄을 지키고, 긴 줄만 더 나눈다."""
    credit = "원본 영상: 스피드엑셀, 엑셀 고수되기 - 기본 함수 한번에 마스터하기\nyoutu.be/o-cbrGGb0bk · CC BY"
    lines = demo_reel.wrap(credit, 30, demo_reel.W - 120).split("\n")
    assert lines[-1] == "youtu.be/o-cbrGGb0bk · CC BY" and len(lines) >= 2
    f = demo_reel.font(30)
    assert all(f.getlength(line) <= demo_reel.W - 120 for line in lines)
