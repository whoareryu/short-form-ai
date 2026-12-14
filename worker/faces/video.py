"""preprocess가 얼굴을 찾을 표본 프레임: 초당 5장, 긴 변 1280 이하 RGB를 ffmpeg에서 하나씩 읽는다."""

import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from media.probe import SOURCE_INPUT, MediaInfo
from render.compose import TO_SDR, hdr_to_sdr_supported

MAX_SIDE = 1280


def sample_size(width: int, height: int) -> tuple[int, int]:
    scale = min(1.0, MAX_SIDE / max(width, height))
    return max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)


def sample_frames(src: Path, info: MediaInfo, fps: int) -> Iterator[np.ndarray]:
    """회전을 적용한 화면(HDR은 렌더와 같은 SDR 변환)을 fps장/초로. 메모리에는 한 장씩만 둔다."""
    w, h = sample_size(info.width, info.height)
    vf = (TO_SDR + "," if info.hdr and hdr_to_sdr_supported() else "") + f"fps={fps},scale={w}:{h}"
    size = w * h * 3
    with tempfile.TemporaryFile() as err:
        # 디코딩 스레드는 ffmpeg에 맡긴다: 10분 1080p에서 -threads 4는 31초, 자동은 15초(2026-12-14 측정)
        proc = subprocess.Popen(["ffmpeg", "-v", "error", *SOURCE_INPUT, "-i", str(src), "-vf", vf, "-an",
                                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=err)
        try:
            while len(chunk := proc.stdout.read(size)) == size:
                yield np.frombuffer(chunk, np.uint8).reshape(h, w, 3)
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
            code = proc.wait()
        if code != 0:
            err.seek(0)
            raise RuntimeError(f"ffmpeg 표본 프레임 실패(종료 코드 {code}): {err.read().decode('utf-8', 'replace')[-2000:]}")
