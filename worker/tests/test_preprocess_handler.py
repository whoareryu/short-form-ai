"""preprocess 처리기 테스트. 합성 영상으로 음성 판정을 확인한다."""

import shutil
import tempfile

import pytest

from runner.handlers import HANDLERS
from runner.handlers.preprocess import handle_preprocess
from runner.jobs import Context, Job

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def run(video):
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    return handle_preprocess(job, Context(job=job, artifact_urls=lambda put, get: {}))


def test_tone_audio_is_speech(make_video):
    assert run(make_video(4)) == {"media_kind": "speech", "persons": []}


def test_no_audio_is_silent(make_video):
    assert run(make_video(4, audio=None)) == {"media_kind": "silent", "persons": []}


def test_all_silence_is_silent(make_video):
    assert run(make_video(4, audio="silence")) == {"media_kind": "silent", "persons": []}


def test_registered():
    assert "preprocess" in HANDLERS


def test_temp_dir_removed(make_video, tmp_path, monkeypatch):
    video = make_video(2)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work))
    run(video)
    assert list(work.iterdir()) == []


def test_leading_silence_then_tone_is_speech(lead_silence_video):
    assert run(lead_silence_video) == {"media_kind": "speech", "persons": []}
