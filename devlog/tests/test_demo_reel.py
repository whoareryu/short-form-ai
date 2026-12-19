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


def test_graph_mixes_voices_at_their_starts_and_moves_playhead():
    graph = demo_reel.filter_graph(600.0, 30.0, False, True, 2.6, 3.3, [0.15, 3.0], (900, 20))
    assert "[7:a]" in graph and "[8:a]" in graph and "adelay=150:all=1" in graph and "adelay=3000:all=1" in graph
    assert "amix=inputs=3" in graph and "[6:v]" in graph and "t/2.6" in graph
    assert "[7:a]" not in demo_reel.filter_graph(600.0, 30.0, False, True)


def test_fit_filter_never_enlarges_source():
    """1080p 가로 원본(1920x1012)은 1.9배로 키우지 않고 원본 크기로 가운데에, 둘레는 흐린 배경."""
    small = demo_reel.fit_filter(1920, 1012, "[x]", "f")
    assert "scale=1920:1012:flags=lanczos,crop=1080:1012" in small and "boxblur" in small
    assert "overlay=(W-w)/2:(H-h)/2" in small and small.endswith("[f]")
    # 4K 가로 원본은 0.89배로 줄여도 화면을 채운다: 흐린 배경 없이 채워 자른다
    big = demo_reel.fit_filter(3840, 2160, "[x]", "f")
    assert big == "[x]scale=3414:1920:flags=lanczos,crop=1080:1920,setsar=1[f]"
    # 세로 1080x1920은 그대로
    assert demo_reel.fit_filter(1080, 1920, "[x]", "f") == "[x]scale=1080:1920:flags=lanczos,crop=1080:1920,setsar=1[f]"


def test_story_graph_crossfades_in_order_then_outro():
    graph = demo_reel.story_graph([6.0, 6.0, 6.0], (1920, 1012), 3.0)
    assert graph.count("xfade=transition=fade:duration=0.4") == 2
    assert "offset=5.6[x1]" in graph and "offset=11.2[x2]" in graph  # 6 - 0.4, 12 - 0.8
    assert "[3:v]loop=-1:1" in graph and f"fade=t=out:st={demo_reel.TITLE}" in graph  # 첫 한 줄은 TITLE초 뒤 사라진다
    assert "trim=duration=17.2,format=yuv420p[main]" in graph and "[4:v]loop" in graph
    assert "[main][outro]concat=n=2" in graph and "atrim=duration=20.2,asetpts=PTS-STARTPTS[base]" in graph and graph.endswith("[a]")
    voiced = demo_reel.story_graph([6.0, 6.0], (1920, 1012), 3.0, [0.15])
    assert "[5:a]aresample" in voiced and "amix=inputs=2" in voiced
    assert "sidechaincompress" not in voiced  # 배경음악이 없으면 덕킹도 없다


def test_story_ducks_music_under_voices():
    """배경음악과 음성이 같이 있으면 음성(옆사슬)이 나오는 동안 배경음악을 줄이고 그 위에 음성을 얹는다."""
    graph = demo_reel.story_graph([6.0, 6.0], (1920, 1012), 3.0, [0.15, 12.1], music=True)
    assert "[5:a]aresample" in graph and "adelay=12100" in graph and "amix=inputs=2:normalize=0:duration=longest" in graph
    assert "apad=whole_dur=14.6,asplit=2[vm][vs];[base]volume=0.125[bed];[bed][vs]sidechaincompress" in graph
    assert graph.endswith("[duck][vm]amix=inputs=2:normalize=0:duration=first,atrim=duration=14.6[a]")
    one = demo_reel.story_graph([6.0, 6.0], (1920, 1012), 3.0, [0.15], music=True)
    assert "[v0]apad" in one and "duration=longest" not in one


def test_story_music_fades_in_and_out_and_starts_to_fit():
    graph = demo_reel.story_graph([6.0, 6.0, 6.0], (1920, 1012), 3.0, music=True)
    assert "afade=t=in:d=0.5" in graph and "afade=t=out:st=18.7:d=1.5" in graph  # 20.2초 영상의 끝 1.5초
    assert "afade" not in demo_reel.story_graph([6.0, 6.0, 6.0], (1920, 1012), 3.0)
    assert demo_reel.body_seconds([6.0, 6.0, 6.0]) == 17.2 and demo_reel.offsets([6.0, 6.0, 6.0]) == [5.6, 11.2]
    # 정해 둔 시작에서 영상 길이만큼 남으면 그대로, 모자라면 곡 끝에서 영상 길이만큼 앞, 짧은 곡은 0초부터
    assert demo_reel.music_start(180.0, 6.0, 33.0) == 6.0
    assert demo_reel.music_start(36.0, 6.0, 33.0) == 3.0
    assert demo_reel.music_start(20.0, 6.0, 33.0) == 0.0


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


def test_script_renders_story_without_enlarging(tmp_path, fake_sfx_dir):
    """실제 FFmpeg로: 가로 원본 세 구간(4+4+5초)을 크로스페이드로 잇고 첫 한 줄 + 마무리 3초, 배경음악. 1080x1920."""
    source = _video(tmp_path / "src.mp4", 20, "640x360")
    track = tmp_path / "track.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=30", "-c:a", "aac",
                    str(track)], check=True)
    segments = tmp_path / "segments.json"
    segments.write_text(json.dumps([{"start": 1.0, "end": 5.0}, {"start": 7.0, "end": 11.0},
                                    {"start": 13.0, "end": 18.0}]), encoding="utf-8")
    out = tmp_path / "reel.mp4"
    subprocess.run([sys.executable, str(ROOT / "devlog/scripts/demo_reel.py"), str(source), str(source), str(out),
                    "--segments", str(segments), "--title", "시험 화면을 봐요", "--credit", "원본: 시험",
                    "--outro", "1분 원본이 12초 숏폼이 됐어요", "CutPick이 골라 줬어요", "--outro-seconds", "3",
                    "--music", str(track), "2"],
                   check=True, env={**os.environ, "CUTPICK_SFX_DIR": str(fake_sfx_dir)})
    assert abs(_seconds(out) - (13.0 - 0.8 + 3.0)) < 0.15
    # 배경음악이 깔려 −14 LUFS 안팎(효과음 없이 음악만), 원본 소리(sine 300Hz)는 쓰지 않는다
    sys.path.insert(0, str(ROOT / "worker"))
    from render import sfx
    assert abs(sfx.loudness(out)["lufs"] - sfx.LOUDNESS) < 1.0
    info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                           "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout.strip()
    assert info == "1080,1920"


def _tone_db(path, freq, start, end, sr=16000):
    """완성 영상 소리에서 [start, end)초의 freq Hz 세기(dB, FFT 크기)."""
    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float64)[int(start * sr):int(end * sr)]
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    k = round(freq * len(x) / sr)
    return 20 * np.log10(spec[k - 2:k + 3].max() + 1e-9)


def test_script_ducks_music_under_voice(tmp_path, fake_sfx_dir):
    """실제 FFmpeg로: 배경음악(440Hz) 위에 음성(1000Hz, 3~5초)을 얹으면 음성이 나오는 동안 배경음악이 6dB 넘게 줄고,
    음성이 끝나면 돌아온다."""
    source = _video(tmp_path / "src.mp4", 20, "640x360")
    track = tmp_path / "track.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=30", "-c:a", "aac",
                    str(track)], check=True)
    voice = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=1000:duration=2",
                    str(voice)], check=True)
    segments = tmp_path / "segments.json"
    segments.write_text(json.dumps([{"start": 1.0, "end": 6.0}, {"start": 8.0, "end": 13.0}]), encoding="utf-8")
    out = tmp_path / "reel.mp4"
    subprocess.run([sys.executable, str(ROOT / "devlog/scripts/demo_reel.py"), str(source), str(source), str(out),
                    "--segments", str(segments), "--title", "시험 화면을 봐요", "--credit", "원본: 시험",
                    "--outro", "1분 원본이 10초 숏폼이 됐어요", "CutPick이 골라 줬어요", "--outro-seconds", "3",
                    "--music", str(track), "0", "--voice", str(voice), "3.0"],
                   check=True, env={**os.environ, "CUTPICK_SFX_DIR": str(fake_sfx_dir)})
    assert abs(_seconds(out) - (10.0 - 0.4 + 3.0)) < 0.15
    under, alone = _tone_db(out, 440, 3.5, 4.5), _tone_db(out, 440, 7.0, 8.0)
    assert alone - under > 6.0, (under, alone)
    assert _tone_db(out, 1000, 3.5, 4.5) > under  # 음성이 배경음악보다 크다


def test_script_demo_mode_still_renders(tmp_path, fake_sfx_dir):
    """데모(기본): 원본 훑기 + 숏폼 + 마무리 카드, 음성 하나."""
    source = _video(tmp_path / "src.mp4", 20)
    short = _video(tmp_path / "short.mp4", 4, "108x192")
    voice = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=500:duration=1",
                    str(voice)], check=True)
    out = tmp_path / "reel.mp4"
    subprocess.run([sys.executable, str(ROOT / "devlog/scripts/demo_reel.py"), str(source), str(short), str(out),
                    "--source-label", "20초 영상", "--credit", "원본: 시험", "--mute-short", "--intro", "2.6",
                    "--outro-seconds", "3.3", "--voice", str(voice), "0.15"],
                   check=True, env={**os.environ, "CUTPICK_SFX_DIR": str(fake_sfx_dir)})
    assert abs(_seconds(out) - (2.6 + 4.0 + 3.3)) < 0.15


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
