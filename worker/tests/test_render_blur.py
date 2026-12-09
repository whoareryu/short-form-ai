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


def test_blur_hides_other_face_keeps_protagonist_and_rest(checker_video, tmp_path):
    plain = run(checker_video, tmp_path / "a", blur=False)
    blurred = run(checker_video, tmp_path / "b", blur=True)
    for t in (0.4, 1.5):  # 첫 컷과 둘째 컷
        a, b = gray(plain, t), gray(blurred, t)
        assert a[P2].var() > 1000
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
