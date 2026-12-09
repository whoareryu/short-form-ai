"""무음 영상 plan: 화면 움직임과 장면 바뀜으로 숏폼 구간과 컷을 고른다(docs/design/worker-silent-plan.md 2장).

원본을 초당 2장, 폭 160 회색으로 읽어 표본마다 밝기와 이전 표본과의 화소 차이만 남긴다(프레임은 한 장씩만 둔다).
"""

import subprocess
import tempfile
from pathlib import Path

import numpy as np

from media.probe import probe
from render.compose import THREADS, TO_SDR, hdr_to_sdr_supported

SAMPLE_FPS = 2
WIDTH = 160
SCENE_MIN_DIFF = 30.0  # 장면 바뀜: 차이가 이 값 이상이면서
SCENE_MEDIAN_TIMES = 3.0  # 그 영상 차이 중앙값의 이 배수 이상
DARK = 16  # 밝기 평균이 이보다 낮은 표본은 쓰지 않는다
EDGE = 0.03  # 처음·끝에서 빼는 비율(인트로·아웃트로)
WINDOW = 45.0
SHORT_VIDEO = 40.0  # 이보다 짧으면 창 1개(영상 전체)
MAX_SHORT = 60.0
LOW_SHARE = 30  # 창 안에서 움직임이 이 백분위 아래인 장면은 뺀다
MIN_SCENE = 1.0
MAX_CUT = 4.0
MIN_TOTAL = 15.0  # 컷 합이 이보다 짧으면 창 전체를 컷 하나로

Cut = tuple[float, float]


def read_samples(src: Path) -> tuple[np.ndarray, np.ndarray]:
    """표본마다 (밝기 평균, 이전 표본과의 화소 차이 평균). 첫 표본의 차이는 0이다."""
    info = probe(src)
    h = max(2, round(WIDTH * info.height / info.width / 2) * 2)
    vf = (TO_SDR + "," if info.hdr and hdr_to_sdr_supported() else "") + f"fps={SAMPLE_FPS},scale={WIDTH}:{h}"
    size = WIDTH * h
    bright, motion, prev = [], [], None
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", THREADS, "-i", str(src), "-vf", vf, "-an",
                                 "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE, stderr=err)
        try:
            while len(chunk := proc.stdout.read(size)) == size:
                frame = np.frombuffer(chunk, np.uint8).astype(np.int16)
                bright.append(frame.mean())
                motion.append(0.0 if prev is None else np.abs(frame - prev).mean())
                prev = frame
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
            code = proc.wait()
        if code != 0:
            err.seek(0)
            raise RuntimeError(f"ffmpeg 표본 프레임 실패(종료 코드 {code}): {err.read().decode('utf-8', 'replace')[-2000:]}")
    if not bright:
        raise ValueError("영상 프레임을 읽지 못했다")
    return np.array(bright), np.array(motion)


def pick_shorts(bright: np.ndarray, motion: np.ndarray) -> list[list[Cut]]:
    """숏폼 1~2개의 컷 목록(원본 기준 초). 숏폼 하나는 한 창 안에 있어 길이가 60초 이하다."""
    n = len(bright)
    duration = n / SAMPLE_FPS
    t = np.arange(n) / SAMPLE_FPS
    usable = (bright >= DARK) & (t >= duration * EDGE) & (t <= duration * (1 - EDGE))
    score = np.where(usable, motion, 0.0)
    scene = (motion >= SCENE_MIN_DIFF) & (motion >= SCENE_MEDIAN_TIMES * np.median(motion))
    if duration < SHORT_VIDEO:
        windows = [(0.0, min(duration, MAX_SHORT))]
    else:
        windows = _windows(score, duration)
    return [_cuts(ws, we, motion, usable, scene) for ws, we in windows]


def _span(ws: float, we: float) -> range:
    return range(int(np.ceil(ws * SAMPLE_FPS)), int(np.floor(we * SAMPLE_FPS)) + 1)


def _windows(score: np.ndarray, duration: float) -> list[Cut]:
    """45초 창을 1초씩 밀며 창 안 움직임 평균을 매기고, 겹치지 않는 두 창 중 점수 합이 가장 큰 쌍을 고른다.

    두 창이 들어갈 자리가 없거나 움직임이 있는 창이 하나뿐이면 가장 좋은 창 하나다.
    """
    lo, hi = duration * EDGE, duration * (1 - EDGE)
    length = min(WINDOW, hi - lo)
    starts = np.arange(lo, hi - length + 1e-9, 1.0)
    total = np.concatenate([[0.0], np.cumsum(score)])
    first = np.ceil(starts * SAMPLE_FPS).astype(int)
    stop = np.minimum(np.floor((starts + length) * SAMPLE_FPS).astype(int) + 1, len(score))
    scores = (total[stop] - total[first]) / (stop - first)
    best = int(np.argmax(scores))
    pair, pair_score = None, 0.0
    gap = int(np.ceil(length))  # 창 시작이 1초 간격이라 이만큼 떨어지면 겹치지 않는다
    i = 0  # j보다 gap 이상 앞선 창 중 가장 좋은 창
    for j in range(gap, len(starts)):
        if scores[j - gap] > scores[i]:
            i = j - gap
        if scores[i] > 0 and scores[j] > 0 and scores[i] + scores[j] > pair_score:
            pair, pair_score = (i, j), scores[i] + scores[j]
    picked = [best] if pair is None else sorted(pair, key=lambda k: -scores[k])
    return [(float(starts[k]), float(starts[k] + length)) for k in picked]


def _cuts(ws: float, we: float, motion: np.ndarray, usable: np.ndarray, scene: np.ndarray) -> list[Cut]:
    span = _span(ws, we)
    span = range(span.start, min(span.stop, len(motion)))
    edges = [span.start] + [i for i in span if i > span.start and scene[i]] + [span.stop]
    scenes = []  # (시작 표본, 끝 표본(포함), 움직임 평균, 가장 활발한 표본)
    for a, b in zip(edges, edges[1:]):
        inner = [i for i in range(a + 1, b) if usable[i]]  # 첫 표본의 차이는 장면 바뀜 자체라 뺀다
        if inner and (b - 1 - a) / SAMPLE_FPS >= MIN_SCENE:
            scenes.append((a, b - 1, float(np.mean(motion[inner])), max(inner, key=lambda i: motion[i])))
    if scenes:
        low = np.percentile([s[2] for s in scenes], LOW_SHARE)
        scenes = [s for s in scenes if s[2] >= low]
    cuts = []
    for a, last, _, peak in scenes:
        start, end = a / SAMPLE_FPS, last / SAMPLE_FPS  # 끝은 그 장면의 마지막 표본(다음 장면이 섞이지 않게)
        if end - start > MAX_CUT:
            start = min(max(start, peak / SAMPLE_FPS - MAX_CUT / 2), end - MAX_CUT)
            end = start + MAX_CUT
        cuts.append((start, end))
    if sum(e - s for s, e in cuts) < MIN_TOTAL:
        return [(ws, we)]
    return cuts
