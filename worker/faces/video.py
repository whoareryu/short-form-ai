"""preprocess가 얼굴을 찾을 표본 프레임: 초당 5장, 긴 변 1280 이하 RGB를 ffmpeg에서 하나씩 읽는다."""

import queue
import subprocess
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from media.probe import SOURCE_INPUT, MediaInfo
from render.compose import TO_SDR, hdr_to_sdr_supported

MAX_SIDE = 1280
# 미리 읽어 둘 프레임 수(1280×720이면 약 44MB). 검출하는 동안 ffmpeg가 쉬지 않게 한다: 10분 영상 얼굴 찾기가
# 3초쯤 준다(2026-12-14 측정, docs/review-verification/worker-gpu-pc.md)
PREFETCH = 16


def sample_size(width: int, height: int) -> tuple[int, int]:
    scale = min(1.0, MAX_SIDE / max(width, height))
    return max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)


def sample_frames(src: Path, info: MediaInfo, fps: int, start: float = 0.0,
                  duration: float | None = None) -> Iterator[np.ndarray]:
    """회전을 적용한 화면(HDR은 렌더와 같은 SDR 변환)을 fps장/초로. 메모리에는 PREFETCH장까지만 둔다.
    start·duration을 주면 그 구간만 읽는다(i번째 프레임은 start + i/fps초, 영상 여행일지의 후보 창)."""
    w, h = sample_size(info.width, info.height)
    vf = (TO_SDR + "," if info.hdr and hdr_to_sdr_supported() else "") + f"fps={fps},scale={w}:{h}"
    size = w * h * 3
    with tempfile.TemporaryFile() as err:
        # 디코딩 스레드는 ffmpeg에 맡긴다: 10분 1080p에서 -threads 4는 31초, 자동은 15초(2026-12-14 측정)
        window = ([*(["-ss", f"{start:.3f}"] if start > 0 else []), *(["-t", f"{duration:.3f}"] if duration else [])])
        proc = subprocess.Popen(["ffmpeg", "-v", "error", *window, *SOURCE_INPUT, "-i", str(src), "-vf", vf, "-an",
                                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=err)
        chunks: queue.Queue[bytes | None] = queue.Queue(PREFETCH)

        def read() -> None:
            try:
                while len(chunk := proc.stdout.read(size)) == size:
                    chunks.put(chunk)
            finally:
                chunks.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            while (chunk := chunks.get()) is not None:
                yield np.frombuffer(chunk, np.uint8).reshape(h, w, 3)
        finally:
            if proc.poll() is None:
                proc.kill()
            while reader.is_alive():  # 중간에 멈췄으면 꽉 찬 큐에 막힌 읽기 스레드를 풀어 준다
                try:
                    chunks.get(timeout=0.1)
                except queue.Empty:
                    pass
            proc.stdout.close()
            code = proc.wait()
        if code != 0:
            err.seek(0)
            raise RuntimeError(f"ffmpeg 표본 프레임 실패(종료 코드 {code}): {err.read().decode('utf-8', 'replace')[-2000:]}")
