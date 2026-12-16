"""가변 프레임레이트(VFR) 원본 싱크 테스트. 프레임마다 자기 시각(ms)을 16비트 줄무늬로 새기고 0.5초마다 비프를 넣은
합성 영상으로, 렌더 결과의 영상·소리·흐림 상자 대응이 원본 시각과 맞는지 본다(docs/review-verification/worker-vfr.md)."""

import json
import shutil
import subprocess

import numpy as np
import pytest

from faces.timeline import cut_frames, source_time
from media.probe import probe
from render.compose import base_size, build_decode_command, rate
from runner.handlers.render import eval_rate, render_short

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")

BITS, STRIPE = 16, 20
CUTS = [{"start": 0.4, "end": 1.3}, {"start": 1.7, "end": 2.6}, {"start": 3.2, "end": 4.1}]
SAMPLE = 0.01  # 줄무늬 값과 컨테이너 시각의 차이(흔들림을 넣은 구간에서 8ms까지 난다)


@pytest.fixture(scope="module")
def vfr_video(tmp_path_factory):
    """0~1.5초 30fps, 1.5~3초 15fps(어두운 곳처럼 프레임 떨굼), 3~4.5초 30fps에 ±8ms 흔들림."""
    src = tmp_path_factory.mktemp("vfr") / "vfr.mp4"
    pts = "if(lt(N\\,45)\\,N/30\\,if(lt(N\\,68)\\,1.5+(N-45)/15\\,3+(N-68)/30+(mod(N\\,3)-1)*0.008))/TB"
    code = (f"geq=lum='if(mod(floor(floor(T*1000+0.5)/pow(2\\,floor(X/{STRIPE})))\\,2)\\,235\\,16)'"
            ":cb=128:cr=128")
    beep = "aevalsrc='if(lt(mod(t\\,0.5)\\,0.04)\\,0.8*sin(2*PI*1000*t)\\,0)':s=48000:d=4.6"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"color=black:s={BITS * STRIPE}x180:r=30:d=3.75,settb=1/90000,setpts='{pts}',{code}",
                    "-f", "lavfi", "-i", beep, "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast",
                    "-qp", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)],
                   check=True, capture_output=True)
    return src


def frame_times(path) -> list[float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True).stdout
    return sorted(float(f["pts_time"]) for f in json.loads(out)["frames"])


def code(row) -> float:
    """한 줄을 16칸으로 나눠 새긴 시각(초)을 읽는다."""
    step = len(row) / BITS
    return sum(1 << k for k in range(BITS) if row[int(step * (k + 0.5))] > 128) / 1000


def shown(pts: list[float], t: float) -> float:
    """원본 t초에 화면에 떠 있는 프레임 시각."""
    return pts[max(0, int(np.searchsorted(pts, t + 1e-6, side="right")) - 1)]


def out_distance(t: float, lo: float, hi: float) -> float:
    """원본 [lo, hi)에 떠 있던 프레임이 EDL대로라면 나와야 할 숏폼 구간들에서 출력 t초가 얼마나 벗어났는지(안이면 0)."""
    best, t0 = float("inf"), 0.0
    for c in CUTS:
        a, b = max(lo, c["start"]), min(hi, c["end"])
        if a < b:
            a, b = t0 + a - c["start"], t0 + b - c["start"]
            best = min(best, 0.0 if a - 1e-6 <= t < b else min(abs(t - a), abs(t - b)))
        t0 += c["end"] - c["start"]
    return best


def test_source_is_variable_frame_rate(vfr_video):
    pts = frame_times(vfr_video)
    gaps = np.diff(pts)
    assert gaps.min() == pytest.approx(1 / 30, abs=0.01) and gaps.max() == pytest.approx(1 / 15, abs=0.001)
    assert probe(vfr_video).fps == pytest.approx(25, abs=0.3)


def test_blur_frames_match_timeline_source_time(vfr_video):
    # 두 단계 첫 단계의 n번째 프레임이 흐림 시간선(source_time)이 가리키는 원본 시각에 떠 있는 프레임이다
    info = probe(vfr_video)
    pts, fps = frame_times(vfr_video), eval_rate(rate(info.fps))
    w, h = base_size(info.width, info.height)
    raw = subprocess.run(build_decode_command(vfr_video, info, {"cuts": CUTS}), check=True, capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    assert len(frames) == sum(b - a for a, b in (cut_frames(c, fps) for c in CUTS))
    errs = [code(f[h // 2, :, 0]) - shown(pts, source_time(CUTS, n, fps)) for n, f in enumerate(frames)]
    assert max(map(abs, errs)) <= SAMPLE


@pytest.mark.parametrize("blur", [False, True])
def test_render_keeps_video_audio_and_cuts_in_sync(vfr_video, tmp_path, blur):
    # 한 단계·두 단계 모두: 출력 프레임마다 새긴 원본 프레임이 EDL대로 나와야 할 시각에서 한 프레임 안이고, 컷 첫 프레임은
    # 컷 시작 뒤 첫 격자 시각에 떠 있던 프레임, 비프(소리)는 EDL 그대로다. 출력은 원본 평균 프레임 수 격자에 놓인다
    info = probe(vfr_video)
    pts = frame_times(vfr_video)
    frame = 1 / eval_rate(rate(info.fps))
    track = [[t / 5, 0.0, 0.0, 0.05, 0.05] for t in range(23)]  # 왼쪽 위 구석(줄무늬 가운데 줄은 덮지 않는다)
    edl = {"cuts": CUTS, "subtitles": [{"text": "자막", "start": 0.2, "end": 0.6}]}
    out = render_short(vfr_video, info, edl, tmp_path / "w", [track] if blur else None)
    out_pts = frame_times(out)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-fps_mode", "passthrough", "-f", "rawvideo",
                          "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 1920, 1080)
    assert len(frames) == len(out_pts)
    steps = np.diff(out_pts) / frame  # 한 단계는 컷 경계에서 소리에 맞추느라 한 프레임을 비울 수 있다
    assert np.allclose(steps, np.round(steps), atol=0.01) and set(np.round(steps)) <= {1, 2}
    for t, f in zip(out_pts, frames):
        c = code(f[960])
        k = int(np.argmin(np.abs(np.asarray(pts) - c)))
        hi = pts[k + 1] if k + 1 < len(pts) else pts[k] + frame
        assert out_distance(t, pts[k], hi) <= frame + SAMPLE, (t, c)
    n = 0
    for cut in CUTS:  # 컷마다 cut_frames만큼 프레임이 나온다
        k, end = cut_frames(cut, 1 / frame)  # 컷 시작에서 한 프레임 안의 첫 격자 시각부터
        assert k * frame - cut["start"] < frame and abs(code(frames[n][960]) - shown(pts, k * frame)) <= SAMPLE
        n += end - k
    assert n == len(frames)

    audio = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le",
                            "-"], check=True, capture_output=True).stdout
    on = np.flatnonzero(np.abs(np.frombuffer(audio, np.float32)) > 0.2)
    beeps = [on[0]] + [on[i] for i in range(1, len(on)) if on[i] - on[i - 1] > 4800]
    starts = [sum(c["end"] - c["start"] for c in CUTS[:i]) for i in range(len(CUTS))]
    expected = [t0 + b - c["start"] for c, t0 in zip(CUTS, starts)
                for b in np.arange(0, 5, 0.5) if c["start"] <= b < c["end"] - 0.03]
    # 한 단계는 concat이 컷마다 영상·소리 중 긴 쪽에 맞춰 소리가 컷당 한 프레임 미만 밀릴 수 있다(일정한 원본도 같다)
    assert np.asarray(beeps) / 48000 == pytest.approx(expected, abs=frame)
    assert out_pts[-1] + frame == pytest.approx(sum(c["end"] - c["start"] for c in CUTS), abs=frame)
