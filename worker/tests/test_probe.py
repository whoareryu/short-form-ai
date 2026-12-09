"""ffprobe·silencedetect 테스트. ffmpeg가 없으면 건너뛴다(CI에는 설치한다)."""

import shutil
import subprocess

import pytest

from media.probe import probe, silences

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg가 없다")


def test_probe_reads_duration_size_audio(make_video):
    info = probe(make_video(3, audio="tone"))
    assert info.duration == pytest.approx(3.0, abs=0.1)
    assert (info.width, info.height, info.rotation) == (640, 360, 0)
    assert info.has_audio is True
    assert probe(make_video(2, audio=None)).has_audio is False


def test_probe_applies_rotation(make_video):
    info = probe(make_video(2, audio="tone", rotate=90))
    assert (info.width, info.height) == (360, 640)
    assert abs(info.rotation) == 90


def test_silences_finds_silent_span(make_video, tmp_path):
    import subprocess
    out = tmp_path / "mix.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=4",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=2", "-filter_complex", "[1][2]concat=n=2:v=0:a=1[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                    str(out)], check=True, capture_output=True)
    spans = silences(out)
    assert spans and spans[0][0] == pytest.approx(0, abs=0.2) and spans[0][1] == pytest.approx(2.0, abs=0.2)


def test_probe_audio_only_raises_value_error(tmp_path):
    import subprocess
    out = tmp_path / "a.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    "-c:a", "aac", str(out)], check=True, capture_output=True)
    with pytest.raises(ValueError, match="영상 스트림이 없다"):
        probe(out)


def test_probe_marks_hdr_transfer(tmp_path):
    # 아이폰 HDR(HLG)처럼 전달 특성이 arib-std-b67이면 hdr
    src = tmp_path / "hlg.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=10:d=1",
                    "-vf", "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc",
                    "-c:v", "ffv1", "-pix_fmt", "yuv420p10le", "-color_primaries", "bt2020",
                    "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", str(src)], check=True, capture_output=True)
    assert probe(src).hdr is True


def test_probe_sdr_is_not_hdr(make_video):
    assert probe(make_video(1)).hdr is False


def test_probe_reads_average_fps(make_video):
    assert probe(make_video(1)).fps == pytest.approx(10.0)
