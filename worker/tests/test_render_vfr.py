"""가변 프레임레이트(VFR) 원본 싱크 테스트. 프레임마다 자기 시각(ms)을 16비트 줄무늬로 새기고 0.5초마다 비프를 넣은
합성 영상으로, 렌더 결과의 영상·소리·흐림 상자 대응이 원본 시각과 맞는지 본다. 시간 단위가 프레임 간격을 나누지 않는
일정한 원본(1ms mkv·webm, 유튜브식 1/16000 mp4)은 VFR로 판정하지 않고 고치기 전 그대로 자르는지도 본다
(docs/review-verification/worker-vfr.md)."""

import dataclasses
import hashlib
import json
import shutil
import subprocess

import numpy as np
import pytest

from faces.timeline import cut_frames, source_time
from media.probe import probe
from render.compose import base_size, build_command, build_decode_command, rate
from runner.handlers.render import eval_rate, render_short

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")

BITS, STRIPE = 16, 20
CUTS = [{"start": 0.4, "end": 1.3}, {"start": 1.7, "end": 2.6}, {"start": 3.2, "end": 4.1}]
SAMPLE = 0.002  # 줄무늬(ms 단위)와 컨테이너 시각의 차이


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
                    "-f", "lavfi", "-i", beep, "-fps_mode", "passthrough", "-enc_time_base", "1/90000", "-c:v",
                    "libx264", "-preset", "ultrafast", "-qp", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)],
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


def src_distance(pts: list[float], c: float, s: float) -> float:
    """새긴 시각 c인 원본 프레임이 떠 있던 구간 [시각, 다음 프레임 시각)에서 원본 s초가 얼마나 벗어났는지(안이면 0)."""
    k = int(np.argmin(np.abs(np.asarray(pts) - c)))
    lo, hi = pts[k], pts[k + 1] if k + 1 < len(pts) else pts[k] + 1
    return lo - s if s < lo else max(0.0, s - hi)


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
    assert gaps.min() == pytest.approx(1 / 30 - 0.016, abs=0.001) and gaps.max() == pytest.approx(1 / 15, abs=0.001)
    info = probe(vfr_video)
    assert info.fps == pytest.approx(25, abs=0.3) and info.vfr is True


def test_blur_frames_match_timeline_source_time(vfr_video):
    # 두 단계 첫 단계의 n번째 프레임이 흐림 시간선(source_time)이 가리키는 원본 시각에서 반 프레임 안에 떠 있던 프레임이다
    info = probe(vfr_video)
    pts, fps = frame_times(vfr_video), eval_rate(rate(info.fps))
    w, h = base_size(info.width, info.height)
    raw = subprocess.run(build_decode_command(vfr_video, info, {"cuts": CUTS}), check=True, capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    assert len(frames) == sum(b - a for a, b in (cut_frames(c, fps) for c in CUTS))
    errs = [src_distance(pts, code(f[h // 2, :, 0]), source_time(CUTS, n, fps)) for n, f in enumerate(frames)]
    assert max(errs) <= 0.5 / fps + SAMPLE


@pytest.mark.parametrize("blur", [False, True])
def test_render_keeps_video_audio_and_cuts_in_sync(vfr_video, tmp_path, blur):
    # 한 단계·두 단계 모두: 출력 프레임마다 새긴 원본 프레임이 EDL대로 나와야 할 시각에서 1.5프레임 안(컷 첫 프레임이 컷
    # 시작 뒤 첫 격자 시각이라 영상이 한 프레임 미만 앞서는 것은 일정한 원본도 같고, 격자 맞춤이 반 프레임을 더한다), 컷 첫 프레임은
    # 컷 시작 뒤 첫 격자 시각에서 반 프레임 안의 프레임, 비프(소리)는 EDL 그대로다. 출력은 원본 평균 프레임 수 격자에 놓인다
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
        assert out_distance(t, pts[k], hi) <= 1.5 * frame + SAMPLE, (t, c)
    n = 0
    for cut in CUTS:  # 컷마다 cut_frames만큼 프레임이 나온다
        k, end = cut_frames(cut, 1 / frame)  # 컷 시작에서 한 프레임 안의 첫 격자 시각부터
        assert k * frame - cut["start"] < frame
        assert src_distance(pts, code(frames[n][960]), k * frame) <= frame / 2 + SAMPLE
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


CFR_CUTS = [{"start": 0.0, "end": 1.234}, {"start": 1.5, "end": 2.0}, {"start": 2.345, "end": 3.789}, {"start": 4.1, "end": 5.9}]
# 시간 단위가 프레임 간격을 나누지 않는 일정한 원본. 격자에 맞추면 프레임이 겹치고 빠졌던 것들(QA, 2026-12-17)
CFR_SOURCES = {
    "mkv-1ms": ("mkv", "testsrc2=s=160x90:r=30000/1001:d=6", ["-c:v", "libx264", "-preset", "ultrafast"]),
    "webm-1ms": ("webm", "testsrc2=s=160x90:r=30:d=6", ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8"]),
    # 유튜브식: 1/16000에 16칸 단위로 찍혀 간격이 528·544로 흔들리고 avg_frame_rate가 공칭(30000/1001)과 다르다
    "mp4-16k": ("mp4", "testsrc2=s=160x90:r=30000/1001:d=6,settb=1/16000,setpts='floor(N*16000*1001/30000/16+0.5)*16'",
                ["-fps_mode", "passthrough", "-enc_time_base", "1/16000", "-video_track_timescale", "16000",
                 "-c:v", "libx264", "-preset", "ultrafast"]),
}


@pytest.mark.parametrize("name", CFR_SOURCES)
def test_constant_rate_sources_are_cut_as_before(tmp_path, name):
    ext, video, enc = CFR_SOURCES[name]
    src = tmp_path / f"cfr.{ext}"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", video, *enc, "-pix_fmt", "yuv420p", str(src)],
                   check=True, capture_output=True)
    info = probe(src)
    assert info.vfr is False
    if name == "mp4-16k":
        assert info.fps != pytest.approx(30000 / 1001, abs=1e-4)
    edl = {"cuts": CFR_CUTS}
    # 일정한 원본은 격자 맞춤 없이 고치기 전 명령 그대로다
    assert not any("fps=" in a for a in build_command(src, info, edl, [], tmp_path / "o.mp4")
                   + build_decode_command(src, info, edl))
    # 두 단계 첫 단계가 원본 프레임을 source_time 그대로 겹침 없이 쓴다. VFR로 잘못 판정돼도(격자 맞춤) 같다
    w, h = base_size(info.width, info.height)
    size = w * h * 3
    hashes = lambda raw: [hashlib.md5(raw[i:i + size]).hexdigest() for i in range(0, len(raw), size)]  # noqa: E731
    whole = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vf", f"scale={w}:{h},setsar=1", "-fps_mode",
                            "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True)
    index = {m: k for k, m in enumerate(hashes(whole.stdout))}
    fps = eval_rate(rate(info.fps))
    for vfr in (False, True):
        cmd = build_decode_command(src, dataclasses.replace(info, vfr=vfr), edl)
        got = [index.get(m, -1) for m in hashes(subprocess.run(cmd, check=True, capture_output=True).stdout)]
        assert got == [round(source_time(CFR_CUTS, n, fps) * fps) for n in range(len(got))], vfr
