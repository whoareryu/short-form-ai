"""릴스 효과음 섞기: 실제 FFmpeg로 소리 크기(−14 LUFS), 효과음 자리, 음성 아래로 줄이기, 배경음악 없음을 본다.
효과음 파일 대신 3 kHz 소리를, 음성 대신 220 Hz 소리를 쓴다."""

import subprocess

import numpy as np
import pytest

from render import sfx


def _tone(path, freq, seconds, amp=0.5):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency={freq}:duration={seconds}:sample_rate=48000", "-af", f"volume={amp}", str(path)],
                   check=True)
    return path


@pytest.fixture
def fx(tmp_path):
    folder = tmp_path / "sfx"
    folder.mkdir()
    for s in sfx.SFX.values():
        _tone(folder / s.file, 3000, s.start + s.length + 0.2)
    return folder


def _video(path, seconds, voice=None):
    """검은 화면 + (voice가 있으면 0.5~2.5초 220 Hz, 없으면 무음)."""
    audio = (["-f", "lavfi", "-i", f"sine=frequency=220:duration=2:sample_rate=48000"] if voice
             else ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={seconds}"])
    af = ["-af", f"adelay=500:all=1,apad=whole_dur={seconds}"] if voice else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s=108x192:d={seconds}:r=30",
                    *audio, *af, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(seconds),
                    str(path)], check=True)
    return path


def _band_db(path, start, end, low, high):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ss", str(start), "-to", str(end), "-ac", "1",
                          "-ar", "48000", "-f", "f32le", "-"], check=True, capture_output=True).stdout
    x = np.frombuffer(raw, "<f4")
    spec = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / 48000)
    return 10 * np.log10(spec[(f >= low) & (f <= high)].sum() / len(x) ** 2 + 1e-12)


def test_cues_order_and_bounds():
    assert sfx.cues([1.0, 9.0, 12.0], 8.0, 10.0) == [("pop", 0.0), ("whoosh", 1.0), ("whoosh", 9.0), ("ding", 8.0)]
    assert sfx.cues([], None, 5.0) == [("pop", 0.0)]


def test_missing_sfx_files_are_left_out_with_a_warning(tmp_path, fx, capsys):
    """효과음이 없어도 멈추지 않는다: 없는 것만 빼고, 음성은 그대로 −14 LUFS로 맞춘다."""
    (fx / sfx.SFX["whoosh"].file).unlink()
    video = _video(tmp_path / "v.mp4", 6.0, voice=True)
    out = sfx.finish(video, tmp_path / "o.mp4", [("pop", 0.0), ("whoosh", 4.0), ("ding", 5.0)], 6.0, True, folder=fx)
    assert "fetch_sfx.sh" in capsys.readouterr().err
    assert abs(sfx.loudness(out)["lufs"] - sfx.LOUDNESS) <= 1.0
    assert _band_db(out, 3.8, 4.2, 2800, 3200) < -60  # 빠진 whoosh
    assert _band_db(out, 4.9, 5.4, 2800, 3200) > -60  # 남은 ding


def test_no_sfx_files_at_all_still_renders(tmp_path):
    video = _video(tmp_path / "v.mp4", 4.0, voice=True)
    out = sfx.finish(video, tmp_path / "o.mp4", [("pop", 0.0), ("ding", 3.0)], 4.0, True, folder=tmp_path)
    assert abs(sfx.loudness(out)["lufs"] - sfx.LOUDNESS) <= 1.0


def test_voice_with_sfx_is_ducked_and_normalized(tmp_path, fx):
    video = _video(tmp_path / "v.mp4", 6.0, voice=True)
    out = sfx.finish(video, tmp_path / "o.mp4", [("pop", 0.0), ("whoosh", 1.5), ("whoosh", 4.0), ("ding", 5.0)], 6.0,
                     True, folder=fx)
    assert abs(sfx.loudness(out)["lufs"] - sfx.LOUDNESS) <= 1.0
    assert sfx.loudness(out)["true_peak"] <= 0.0
    voice = _band_db(out, 0.8, 2.2, 150, 300)
    ducked = _band_db(out, 1.3, 1.7, 2800, 3200)  # 음성이 나올 때 whoosh
    free = _band_db(out, 3.8, 4.2, 2800, 3200)  # 음성이 없을 때 whoosh
    assert ducked < voice - 6  # 효과음은 음성보다 작다
    assert ducked < free  # 음성이 나오면 더 줄인다
    assert _band_db(out, 2.9, 3.3, 20, 20000) < voice - 40  # 아무것도 없는 곳은 조용하다(배경음악 없음)
    # 화면은 다시 인코딩하지 않는다
    codec = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout.strip()
    assert codec == "h264"


def test_sfx_only_without_voice(tmp_path, fx):
    video = _video(tmp_path / "v.mp4", 4.0)
    out = sfx.finish(video, tmp_path / "o.mp4", [("pop", 0.0), ("whoosh", 2.0), ("ding", 3.0)], 4.0, False, folder=fx)
    assert abs(sfx.loudness(out)["lufs"] - sfx.LOUDNESS) <= 1.5
    assert _band_db(out, 1.6, 2.2, 2800, 3200) > -60
