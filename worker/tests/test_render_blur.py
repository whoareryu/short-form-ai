"""render 얼굴 흐림(두 단계 경로) 테스트. 체크무늬 합성 영상과 손으로 쓴 faces.json으로 확인한다."""

import json
import shutil
import subprocess

import numpy as np
import pytest

import runner.handlers.render as render
from media.probe import probe
from runner.handlers.render import handle_render
from runner.jobs import Context, Job

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")

CUTS = [{"start": 0, "end": 0.8}, {"start": 1.2, "end": 2.4}]
FACES = {"version": 1, "sample_fps": 5, "tracks": [
    # 주인공(p1): 왼쪽 위
    {"track_id": "t1", "person_id": "p1", "boxes": [[t / 5, 0.05, 0.1, 0.15, 0.2] for t in range(13)]},
    # 다른 사람(p2): 가운데
    {"track_id": "t2", "person_id": "p2", "boxes": [[t / 5, 0.4, 0.4, 0.2, 0.2] for t in range(13)]},
]}


@pytest.fixture
def checker_video(tmp_path):
    src = tmp_path / "checker.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "nullsrc=s=640x360:r=10:d=2.5,geq=lum='if(mod(floor(X/16)+floor(Y/16),2),235,16)'"
                          ":cb=128:cr=128",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2.5", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True, capture_output=True)
    return src


def run(video, out, *, blur, protagonists=("p1",), faces=FACES, edl=None):
    if faces is not None:
        (out / "analysis").mkdir(parents=True, exist_ok=True)
        (out / "analysis/faces.json").write_text(json.dumps(faces), encoding="utf-8")
    edl = edl or {"version": 1, "cuts": CUTS, "hook_title": "훅"}
    payload = {"protagonist_person_ids": list(protagonists), "blur_enabled": blur,
               "shorts": [{"short_id": "s1", "index": 0, "title": "t", "style": "highlight", "start": 0, "end": 3,
                           "edl": edl}]}
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1, payload=payload, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put},  # noqa: E731
                             "get": {n: (out / n).as_uri() for n in get}}
    handle_render(job, Context(job=job, artifact_urls=urls))
    return out / "shorts/s1.mp4"


def gray(path, seconds):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path), "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(1920, 1080).astype(float)


# 가로 원본은 1080×608로 y 656부터 놓인다
P2 = (slice(900, 1020), slice(440, 640))  # 흐릴 상자 안쪽
P1 = (slice(730, 830), slice(70, 200))  # 주인공 상자 안쪽
OUTSIDE = (slice(900, 1020), slice(800, 1000))


@pytest.mark.parametrize("extra, kept", [
    ({"protagonist_person_ids": ["p1"]}, "t1"),  # 예전 payload: protagonist_track_ids 키 없음
    ({"protagonist_person_ids": [], "protagonist_track_ids": ["t1"]}, "t1"),  # 인물을 나눠 트랙으로 고름
    ({"protagonist_person_ids": ["p2"], "protagonist_track_ids": []}, "t2"),
    ({"protagonist_person_ids": [], "protagonist_track_ids": ["t2"]}, "t2"),
])
def test_load_blur_tracks_reads_person_and_track_ids(tmp_path, extra, kept):
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis/faces.json").write_text(json.dumps(FACES), encoding="utf-8")
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1, payload={}, source_url="")
    ctx = Context(job=job, artifact_urls=lambda put, get: {"put": {}, "get": {n: (tmp_path / n).as_uri() for n in get}})
    work = tmp_path / "work"
    work.mkdir()
    blurred = render.load_blur_tracks(ctx, {"blur_enabled": True, **extra}, work)
    other = next(t for t in FACES["tracks"] if t["track_id"] != kept)
    assert [b[0][1] for b in blurred] == [other["boxes"][0][1]]


def test_blur_hides_other_face_keeps_protagonist_and_rest(checker_video, tmp_path):
    plain = run(checker_video, tmp_path / "a", blur=False)
    blurred = run(checker_video, tmp_path / "b", blur=True)
    for t in (0.4, 1.5):  # 첫 컷과 둘째 컷
        a, b = gray(plain, t), gray(blurred, t)
        assert a[P2].var() > 1000
        assert b[P2].var() < a[P2].var() * 0.1
        assert b[P1].var() == pytest.approx(a[P1].var(), rel=0.2)
        assert b[OUTSIDE].var() == pytest.approx(a[OUTSIDE].var(), rel=0.2)


# 번호판(plates)은 주인공과 상관없이 흐린다. 모든 얼굴이 주인공이어도 번호판 자리(P2와 같은 가운데)는 흐린다
PLATES = {**FACES, "plates": [{"track_id": "plate-1", "boxes": [[t * 0.4, 0.4, 0.4, 0.2, 0.2] for t in range(7)]}]}


def test_blur_hides_plates_even_when_every_face_is_protagonist(checker_video, tmp_path):
    plain = run(checker_video, tmp_path / "a", blur=False, faces=PLATES)
    blurred = run(checker_video, tmp_path / "b", blur=True, protagonists=("p1", "p2"), faces=PLATES)
    for t in (0.4, 1.5):
        a, b = gray(plain, t), gray(blurred, t)
        assert b[P2].var() < a[P2].var() * 0.1
        assert b[P1].var() == pytest.approx(a[P1].var(), rel=0.2)
        assert b[OUTSIDE].var() == pytest.approx(a[OUTSIDE].var(), rel=0.2)


def test_blurred_output_matches_one_step_size_length_audio(checker_video, tmp_path):
    plain = probe(run(checker_video, tmp_path / "a", blur=False))
    blurred = probe(run(checker_video, tmp_path / "b", blur=True))
    assert (blurred.width, blurred.height) == (plain.width, plain.height) == (1080, 1920)
    assert blurred.duration == pytest.approx(plain.duration, abs=0.12)
    assert blurred.has_audio


def test_blurred_keeps_overlays(checker_video, tmp_path):
    blurred = run(checker_video, tmp_path / "b", blur=True)
    plain = run(checker_video, tmp_path / "a", blur=False)
    band = (slice(200, 420), slice(0, 1080))  # 훅 띠
    assert gray(blurred, 0.4)[band].mean() == pytest.approx(gray(plain, 0.4)[band].mean(), abs=8)


@pytest.mark.parametrize("kwargs", [
    {"blur": False},
    {"blur": True, "faces": None},  # faces.json이 없다(설치 전 preprocess)
    {"blur": True, "protagonists": ("p1", "p2")},  # 흐릴 사람이 없다
    {"blur": False, "faces": PLATES},  # 흐림을 끄면 번호판도 흐리지 않는다
    {"blur": True, "edl": {"version": 1, "cuts": [{"start": 0, "end": 0.5}]},
     "faces": {"version": 1, "sample_fps": 5, "tracks": [
         {"track_id": "t1", "person_id": None, "boxes": [[2.0, 0.4, 0.4, 0.2, 0.2]]}]}},  # 구간 밖
])
def test_one_step_command_when_nothing_to_blur(checker_video, tmp_path, monkeypatch, kwargs):
    def boom(*a, **k):
        raise AssertionError("두 단계 경로를 쓰면 안 된다")

    monkeypatch.setattr(render, "render_blurred", boom)
    seen = []
    real = render.build_command
    monkeypatch.setattr(render, "build_command", lambda *a: seen.append(a) or real(*a))
    run(checker_video, tmp_path / "o", **kwargs)
    assert len(seen) == 1


def test_to_base_pixels_follows_crop_and_scale():
    from render.compose import base_size, to_base_pixels

    assert base_size(640, 360) == (1080, 608)
    assert to_base_pixels((0.4, 0.4, 0.2, 0.2), 640, 360) == (432, 243, 648, 365)
    # 1:2 세로 원본은 가운데 720×1280을 잘라 1.5배로 늘린다(위아래 80px씩 잘림)
    assert base_size(720, 1440) == (1080, 1920)
    assert to_base_pixels((0.25, 0.5, 0.5, 0.25), 720, 1440) == (270, 960, 810, 1500)


def test_decode_frames_match_timeline_source_times(tmp_path):
    # 컷 경계가 프레임 사이에 있어도 첫 ffmpeg가 내보내는 프레임마다 Timeline이 같은 원본 시각을 가리킨다
    from faces.timeline import cut_frames, source_time
    from render.compose import build_decode_command, base_size

    src = tmp_path / "count.mp4"  # 프레임 N의 밝기가 16 + 6N(10fps, 3초)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "nullsrc=s=320x180:r=10:d=3,geq=lum='16+6*N':cb=128:cr=128",
                    "-c:v", "libx264", "-qp", "0", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)],
                   check=True, capture_output=True)
    info = probe(src)
    cuts = [{"start": 0.05, "end": 0.33}, {"start": 0.71, "end": 0.74}, {"start": 1.03, "end": 1.58},
            {"start": 2.0, "end": 2.27}, {"start": 2.49, "end": 2.96}]
    raw = subprocess.run(build_decode_command(src, info, {"cuts": cuts}), check=True, capture_output=True).stdout
    w, h = base_size(info.width, info.height)
    frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    seen = [round(float(f[..., 1].mean()) * 219 / 255 / 6) for f in frames]  # 녹색 ≈ 밝기(회색)
    assert len(frames) == sum(b - a for a, b in (cut_frames(c, 10) for c in cuts))
    assert seen == [round(source_time(cuts, n, 10) * 10) for n in range(len(frames))]


def test_to_base_pixels_with_reframe_crop_only_shifts():
    from render.compose import base_size, to_base_pixels

    assert base_size(1920, 1080, reframe=True) == (606, 1080)
    # 크롭 x 656: 원본 화소에서 656을 빼기만 한다(키우지 않는다)
    assert to_base_pixels((0.4, 0.25, 0.1, 0.5), 1920, 1080, 656) == (112, 270, 304, 810)


# 리프레이밍 + 흐림: 640×360 원본의 202×360 크롭(x 26, cx 0.2)을 1080×1920으로 약 5.35배 키운다
REFRAME_FACES = {"version": 1, "sample_fps": 5, "tracks": [
    {"track_id": "t1", "person_id": "p2", "boxes": [[t / 5, 0.1, 0.4, 0.08, 0.2] for t in range(13)]},
]}
R_FACE = (slice(850, 1050), slice(267, 417))  # 흐릴 상자 안쪽(원본 x 64~115 → 크롭 38~89)
R_OUTSIDE = (slice(850, 1050), slice(802, 1042))  # 크롭 안이지만 얼굴 밖(크롭 150~195)


def test_blur_with_reframe_uses_crop_pixels(checker_video, tmp_path):
    edl = {"version": 1, "cuts": CUTS, "hook_title": "훅", "reframe": [{"t": 0.0, "cx": 0.2, "cy": 0.5}]}
    plain = run(checker_video, tmp_path / "a", blur=False, faces=REFRAME_FACES, edl=dict(edl))
    blurred = run(checker_video, tmp_path / "b", blur=True, faces=REFRAME_FACES, edl=dict(edl))
    assert (probe(blurred).width, probe(blurred).height) == (1080, 1920)
    for t in (0.4, 1.5):
        a, b = gray(plain, t), gray(blurred, t)
        assert a[R_FACE].var() > 1000
        assert b[R_FACE].var() < a[R_FACE].var() * 0.1
        assert b[R_OUTSIDE].var() == pytest.approx(a[R_OUTSIDE].var(), rel=0.2)


@pytest.mark.parametrize("offset", [0.0, 1.37])
def test_late_cuts_seek_but_keep_trim_frames(tmp_path, offset):
    # 컷마다 원본을 시작 1초 앞에서 열어도(-ss) 원본 전체를 열 때와 바이트까지 같은 프레임이 나온다.
    # 시작 시각이 0이 아닌 원본도 같다. 프레임 수는 Timeline 계산(cut_frames)과 맞는다
    from faces.timeline import cut_frames
    from render.compose import base_size, build_decode_command

    src = tmp_path / "count.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "nullsrc=s=160x90:r=10:d=12,geq=lum='16+N':cb=128:cr=128",
                    "-c:v", "libx264", "-qp", "0", "-g", "25", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-output_ts_offset", str(offset), str(src)], check=True, capture_output=True)
    info = probe(src)
    cuts = [{"start": 0.05, "end": 0.33}, {"start": 5.999, "end": 6.5}, {"start": 9.03, "end": 9.58},
            {"start": 3.2, "end": 4.4}]
    cmd = build_decode_command(src, info, {"cuts": cuts})
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "-ss"] == ["4.999", "8.030", "2.200"]  # 첫 컷은 건너뛰지 않는다
    whole = [a for i, a in enumerate(cmd) if a != "-ss" and (i == 0 or cmd[i - 1] != "-ss")]
    seeked = subprocess.run(cmd, check=True, capture_output=True).stdout
    assert seeked == subprocess.run(whole, check=True, capture_output=True).stdout
    w, h = base_size(info.width, info.height)
    assert len(seeked) // (w * h * 3) == sum(b - a for a, b in (cut_frames(c, 10) for c in cuts))
