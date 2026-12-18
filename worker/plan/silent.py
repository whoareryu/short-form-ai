"""무음 영상 plan: 장면 바뀜으로 후보 장면을 나누고 대표 프레임을 뽑는다(docs/design/worker-silent-plan.md 2장).

원본을 초당 2장, 폭 160 회색으로 읽어 표본마다 밝은 곳(상위 1%) 밝기, 이전 표본과의 화소 차이, 화면 전체 밝기 변화만 남긴다
(프레임은 한 장씩만 둔다).
어떤 장면을 쓸지는 Claude가 대표 프레임을 보고 고른다(llm.tasks.pick_scenes).
"""

import subprocess
import tempfile
from pathlib import Path

import numpy as np

from media.probe import SOURCE_INPUT, probe
from render.compose import NO_METADATA, THREADS, TO_SDR, hdr_to_sdr_supported

SAMPLE_FPS = 2
WIDTH = 160
SCENE_MIN_DIFF = 30.0  # 장면 바뀜: 차이가 이 값 이상이면서
SCENE_MEDIAN_TIMES = 3.0  # 그 영상 차이 중앙값의 이 배수 이상
DARK = 40  # 밝은 곳(상위 1%) 밝기가 이보다 낮은 표본(검은 화면·페이드)은 쓰지 않는다. 모닥불처럼 어두워도 밝은 곳이 있으면 쓴다
FADE_SHIFT = 3.0  # 화면 전체 밝기 변화가 이 이상이면서
FADE_SHARE = 0.9  # 움직임의 이 비율 이상인 표본은 페이드다(실측: 페이드 0.95~1.0, 모닥불 일렁임 0.86 이하, 보통 장면 0.3 안팎)
STILL = 0.1  # 움직임 평균이 이보다 낮은 장면(멈춘 화면·글자 카드)은 뺀다. 삼각대 풍경은 0.3 안팎이라 남는다
SHORT_VIDEO = 40.0  # 이보다 짧으면 숏폼 1개(영상 전체)
MAX_SHORT = 60.0
MAX_CANDIDATES = 40
SPLIT_OVER = 6.0  # 후보가 MAX_CANDIDATES보다 적으면 이보다 긴 장면을 반으로 나눈다(가장 긴 것부터)
CUT = 3.0  # 장면마다 쓰는 컷 길이
MIN_CUT = 2.0  # 이보다 짧은 장면은 후보가 아니다
FRAME_WIDTH = 320  # Claude에게 보낼 대표 프레임 폭

Cut = tuple[float, float]


def read_samples(src: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """표본마다 (밝은 곳 밝기(99번째 백분위), 이전 표본과의 화소 차이 평균, 이전 표본과의 평균 밝기 차이). 첫 표본의 차이는 0이다."""
    info = probe(src)
    h = max(2, round(WIDTH * info.height / info.width / 2) * 2)
    vf = (TO_SDR + "," if info.hdr and hdr_to_sdr_supported() else "") + f"fps={SAMPLE_FPS},scale={WIDTH}:{h}"
    size = WIDTH * h
    bright, motion, shift, prev = [], [], [], None
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", THREADS, *SOURCE_INPUT, "-i", str(src), "-vf", vf, "-an",
                                 "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE, stderr=err)
        try:
            while len(chunk := proc.stdout.read(size)) == size:
                frame = np.frombuffer(chunk, np.uint8).astype(np.int16)
                bright.append(np.percentile(frame, 99))
                motion.append(0.0 if prev is None else np.abs(frame - prev).mean())
                shift.append(0.0 if prev is None else abs(frame.mean() - prev.mean()))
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
    return np.array(bright), np.array(motion), np.array(shift)


def candidates(bright: np.ndarray, motion: np.ndarray, shift: np.ndarray | None = None, *,
               short_video: float = SHORT_VIDEO) -> list[Cut]:
    """후보 장면마다 쓸 컷(원본 기준 초, 시간순). 영상이 short_video(기본 SHORT_VIDEO)보다 짧으면 빈 목록이다.
    영상 여행일지(diary_compose)는 짧은 클립에서도 후보를 받으려 short_video를 낮춰 부른다.

    장면 바뀜과 쓸 수 있는 표본(밝은 곳이 있는 표본)이 끊기는 곳으로 장면을 나눈다. 어두운 화면 사이는 차이가 작아
    장면 바뀜으로 잡히지 않으므로 검은 화면·페이드에서 나눈다. MIN_CUT초를 못 채우는 장면과 멈춘 장면을 뺀다.
    처음·끝은 일률로 빼지 않는다(끝의 절정 장면도 후보). 제목·아웃트로 카드는 Claude가 보고 뺀다.
    후보가 MAX_CANDIDATES보다 많으면 시간에 고르게 솎고, 적으면 긴 장면을 나눠 채운다.
    컷은 장면 안에서 쓸 수 있는 표본만 담고 페이드에 걸치지 않는 CUT초 창 중, 화면 전체 밝기 변화를 뺀 움직임 평균이
    가장 큰 창이다. 페이드는 밝기가 통째로 바뀌어 움직임이 커 보이므로 그대로 재면 컷이 페이드에 놓인다.
    """
    n = len(bright)
    duration = n / SAMPLE_FPS
    if duration < short_video:
        return []
    usable = bright >= DARK
    scene = (motion >= SCENE_MIN_DIFF) & (motion >= SCENE_MEDIAN_TIMES * np.median(motion))
    edges = [0] + [i for i in range(1, n) if scene[i] or usable[i] != usable[i - 1]] + [n]
    # 장면 = 표본 [a, b). 첫 표본의 차이는 장면 바뀜 자체라 움직임 평균에서 뺀다
    pieces = [(a, b) for a, b in zip(edges, edges[1:])
              if usable[a:b].sum() > MIN_CUT * SAMPLE_FPS and motion[a + 1:b][usable[a + 1:b]].mean() >= STILL]
    if len(pieces) > MAX_CANDIDATES:
        keep = np.unique(np.linspace(0, len(pieces) - 1, MAX_CANDIDATES).round().astype(int))
        pieces = [pieces[i] for i in keep]
    while len(pieces) < MAX_CANDIDATES:
        longest = max(range(len(pieces)), key=lambda i: pieces[i][1] - pieces[i][0], default=None)
        if longest is None or (pieces[longest][1] - pieces[longest][0]) / SAMPLE_FPS <= SPLIT_OVER:
            break
        a, b = pieces[longest]
        pieces[longest:longest + 1] = [(a, (a + b) // 2), ((a + b) // 2, b)]
    shift = np.zeros_like(motion) if shift is None else shift
    fade = (shift >= FADE_SHIFT) & (shift >= FADE_SHARE * motion)
    cuts = [_best_cut(a, b, motion - shift, usable, fade) for a, b in pieces]
    return [c for c in cuts if c is not None]


def _best_cut(a: int, b: int, motion: np.ndarray, usable: np.ndarray, fade: np.ndarray) -> Cut | None:
    """표본 [a, b) 안에서 쓸 수 있는 표본만 담고 페이드가 없는 컷 중 움직임 평균이 가장 큰 컷. 컷 끝은 장면의 마지막 표본까지다."""
    k = int(min(CUT, (b - 1 - a) / SAMPLE_FPS) * SAMPLE_FPS)  # 컷이 덮는 표본 간격 수
    if k < MIN_CUT * SAMPLE_FPS:
        return None
    best, best_score = None, -1.0
    for s in range(a, b - k):
        if usable[s:s + k + 1].all() and not fade[s + 1:s + k + 1].any():
            score = float(motion[s + 1:s + k + 1].mean())
            if score > best_score:
                best, best_score = s, score
    return None if best is None else (best / SAMPLE_FPS, (best + k) / SAMPLE_FPS)


def extract_frames(src: Path, cuts: list[Cut], out_dir: Path) -> list[Path]:
    """컷마다 가운데 프레임을 폭 320 JPEG로 뽑는다(HDR이면 렌더와 같은 SDR 변환)."""
    sdr = TO_SDR + "," if probe(src).hdr and hdr_to_sdr_supported() else ""
    paths = []
    for i, (start, end) in enumerate(cuts, 1):
        path = out_dir / f"scene-{i}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", THREADS, "-ss", f"{(start + end) / 2:.3f}",
                        *SOURCE_INPUT, "-i", str(src), "-frames:v", "1", "-vf", f"{sdr}scale={FRAME_WIDTH}:-2", "-q:v", "4",
                        *NO_METADATA, str(path)], check=True, capture_output=True)
        paths.append(path)
    return paths
