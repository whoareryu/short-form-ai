"""얼굴 찾기 표본 프레임(faces.video.sample_frames): 장수, 미리 읽기 스레드 정리."""

import shutil
import threading
import time

import pytest

from faces import video
from faces.video import sample_frames
from media.probe import probe

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def test_sample_frames_reads_all_frames_in_order(make_video):
    src = make_video(4, audio=None, size="320x240")
    frames = list(sample_frames(src, probe(src), 5))
    assert len(frames) == 20
    assert all(f.shape == (240, 320, 3) for f in frames)
    assert any((a != b).any() for a, b in zip(frames, frames[1:]))  # testsrc2는 움직인다: 같은 장만 되풀이하지 않는다


def test_stopping_early_leaves_no_reader_thread(make_video, monkeypatch):
    """한 장만 읽고 멈춰도 꽉 찬 큐에 막힌 읽기 스레드와 ffmpeg가 남지 않는다."""
    monkeypatch.setattr(video, "PREFETCH", 1)
    src = make_video(4, audio=None, size="320x240")
    before = threading.active_count()
    frames = sample_frames(src, probe(src), 5)
    next(frames)
    time.sleep(0.5)  # 읽기 스레드가 다음 장들로 큐를 채우고 막힐 때까지
    frames.close()  # 멈출 때는 ffmpeg를 끝내고 조용히 닫힌다(종료 코드 검사는 끝까지 읽었을 때만)
    assert threading.active_count() == before
