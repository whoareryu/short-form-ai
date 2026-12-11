"""video_encoder 고르기 테스트. 가짜 subprocess.run으로 ffmpeg 목록과 NVENC 시험 인코딩 결과를 흉내 낸다."""

from types import SimpleNamespace

import pytest

from render import compose
from render.compose import video_encoder


@pytest.fixture(autouse=True)
def fresh():
    video_encoder.cache_clear()
    yield
    video_encoder.cache_clear()


def fake_ffmpeg(monkeypatch, encoders, nvenc_ok):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if "-encoders" in cmd:
            return SimpleNamespace(stdout=encoders, returncode=0)
        assert "h264_nvenc" in cmd and cmd[-3:] == ["-f", "null", "-"]  # 시험 인코딩
        return SimpleNamespace(stdout="", returncode=0 if nvenc_ok else 1)

    monkeypatch.setattr(compose.subprocess, "run", run)
    return calls


def test_videotoolbox_first(monkeypatch):
    calls = fake_ffmpeg(monkeypatch, " V....D h264_videotoolbox\n V....D h264_nvenc\n", True)
    assert video_encoder() == ["-c:v", "h264_videotoolbox"]
    assert len(calls) == 1  # NVENC 시험을 하지 않는다


def test_nvenc_when_trial_encode_works(monkeypatch):
    fake_ffmpeg(monkeypatch, " V....D libx264\n V....D h264_nvenc\n", True)
    assert video_encoder() == ["-c:v", "h264_nvenc", "-preset", "p4"]


def test_listed_nvenc_without_gpu_falls_back_to_libx264(monkeypatch):
    fake_ffmpeg(monkeypatch, " V....D libx264\n V....D h264_nvenc\n", False)
    assert video_encoder() == ["-c:v", "libx264", "-preset", "veryfast"]


def test_no_hw_encoder_uses_libx264_without_trial(monkeypatch):
    calls = fake_ffmpeg(monkeypatch, " V....D libx264\n", True)
    assert video_encoder() == ["-c:v", "libx264", "-preset", "veryfast"]
    assert len(calls) == 1


def test_decided_once_per_process(monkeypatch):
    calls = fake_ffmpeg(monkeypatch, " V....D h264_nvenc\n", True)
    video_encoder()
    video_encoder()
    assert len(calls) == 2  # 목록 1번 + 시험 1번
