"""preprocess 처리기 테스트. 합성 영상으로 음성 판정을 확인한다."""

import json
import shutil
import subprocess
import tempfile

import numpy as np
import pytest
from PIL import Image

from faces import models
from faces.models import Det
from runner.handlers import HANDLERS
from runner.handlers.preprocess import handle_preprocess
from runner.handlers import preprocess
from runner.jobs import Context, Job, Rejected

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


@pytest.fixture(autouse=True)
def no_models(tmp_path, monkeypatch):
    """기본은 모델 파일이 없는 상태(설치 승인 전)로 고정한다. cv2가 깔려 있어도 결과가 같다."""
    empty = tmp_path / "no-models"
    empty.mkdir()
    monkeypatch.setattr(models, "MODEL_DIR", empty)


def run(video):
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    return handle_preprocess(job, Context(job=job, artifact_urls=lambda put, get: {}))


def test_tone_audio_is_speech(make_video):
    assert run(make_video(4)) == {"media_kind": "speech", "persons": []}


def test_source_longer_than_limit_is_rejected(make_video, monkeypatch):
    assert preprocess.MAX_SOURCE_SECONDS == 3600  # 계약의 60분
    video = make_video(4)
    monkeypatch.setattr(preprocess, "MAX_SOURCE_SECONDS", 3)
    with pytest.raises(Rejected) as e:
        run(video)
    assert e.value.reason == "source_too_long"
    monkeypatch.setattr(preprocess, "MAX_SOURCE_SECONDS", 5)  # 상한 이하면 받는다
    assert run(video)["media_kind"] == "speech"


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


def test_no_models_skips_faces_and_uploads_nothing(make_video):
    # 설치 승인 전: 인물 없음, faces.json·썸네일을 올리지 않는다(URL을 묻지도 않는다)
    asked = []
    video = make_video(2)
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    result = handle_preprocess(job, Context(job=job, artifact_urls=lambda put, get: asked.append(put) or {}))
    assert result["persons"] == [] and asked == []


def white_box_video(tmp_path, *, audio=True):
    """검은 320x180 바탕에 흰 60x60 상자(가짜 얼굴)가 3초 내내 있다."""
    out = tmp_path / "face.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
           "-i", "color=c=black:s=320x180:r=10:d=3,drawbox=x=100:y=60:w=60:h=60:color=white:t=fill"]
    if audio:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", "aac", "-shortest"]
    subprocess.run(cmd + ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out)],
                   check=True, capture_output=True)
    return out


def fake_detect(frame):
    ys, xs = np.nonzero(frame[:, :, 0] > 200)
    if len(xs) == 0:
        return []
    return [Det(float(xs.min()), float(ys.min()), float(xs.max() - xs.min() + 1), float(ys.max() - ys.min() + 1),
                0.9)]


@pytest.mark.parametrize("audio", [True, False])
def test_fake_models_make_person_thumbnail_and_faces_json(tmp_path, monkeypatch, audio):
    import runner.handlers.preprocess as pre

    monkeypatch.setattr(pre, "load_models", lambda: (fake_detect, lambda frame, det: np.array([1.0, 0.0])))
    video = white_box_video(tmp_path, audio=audio)
    out = tmp_path / "artifacts"
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    result = handle_preprocess(job, Context(job=job, artifact_urls=urls))

    assert result["persons"] == [{"person_id": "p1", "thumbnail_name": "persons/p1.jpg",
                                  "tracks": [{"track_id": "t1", "thumbnail_name": "tracks/t1.jpg"}]}]
    assert Image.open(out / "tracks/t1.jpg").size == (256, 256)  # 트랙 썸네일도 올린다
    assert result["media_kind"] == ("speech" if audio else "silent")  # 무음 영상도 인물을 찾는다
    thumb = Image.open(out / "persons/p1.jpg")
    assert thumb.format == "JPEG" and thumb.size == (256, 256)
    doc = json.loads((out / "analysis/faces.json").read_text(encoding="utf-8"))
    assert doc["version"] == 1 and doc["sample_fps"] == 5
    [track] = doc["tracks"]
    assert track["person_id"] == "p1"
    assert len(track["boxes"]) == pytest.approx(15, abs=1)  # 3초 × 초당 5장
    t, x, y, w, h = track["boxes"][5]
    assert t == pytest.approx(1.0)
    assert (x, y, w, h) == pytest.approx((100 / 320, 60 / 180, 60 / 320, 60 / 180), abs=0.02)


def test_fake_models_without_faces_upload_empty_faces_json(make_video, tmp_path, monkeypatch):
    import runner.handlers.preprocess as pre

    monkeypatch.setattr(pre, "load_models", lambda: (lambda frame: [], lambda frame, det: np.array([1.0])))
    out = tmp_path / "artifacts"
    video = make_video(1)
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    assert handle_preprocess(job, Context(job=job, artifact_urls=urls))["persons"] == []
    assert json.loads((out / "analysis/faces.json").read_text())["tracks"] == []


def test_plates_go_into_faces_json_with_face_tracks(tmp_path, monkeypatch):
    # 번호판 검출기가 있으면 얼굴과 같은 표본 프레임에서 찾아 faces.json의 plates에 넣는다
    import runner.handlers.preprocess as pre

    seen = []

    def detect_plates(frame):
        seen.append(frame.shape)
        return [(0.5, 0.7, 0.1, 0.05, 0.1)]

    monkeypatch.setattr(pre, "load_models", lambda: (fake_detect, lambda frame, det: np.array([1.0, 0.0])))
    monkeypatch.setattr(pre, "load_plate_detector", lambda: detect_plates)
    video = white_box_video(tmp_path)
    out = tmp_path / "artifacts"
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    result = handle_preprocess(job, Context(job=job, artifact_urls=urls))

    assert [p["person_id"] for p in result["persons"]] == ["p1"]  # 인물은 그대로
    doc = json.loads((out / "analysis/faces.json").read_text(encoding="utf-8"))
    assert [t["person_id"] for t in doc["tracks"]] == ["p1"]
    [plate] = doc["plates"]
    assert plate["track_id"] == "plate-1"
    assert len(seen) == len(plate["boxes"]) == pytest.approx(15, abs=1)  # 3초 × 초당 5장
    assert plate["boxes"][1] == pytest.approx([0.2, 0.5, 0.7, 0.1, 0.05])
    assert seen[0] == (180, 320, 3)  # 얼굴 찾기와 같은 표본 프레임


def test_no_plate_models_leave_plates_key_out(tmp_path, monkeypatch):
    import runner.handlers.preprocess as pre

    monkeypatch.setattr(pre, "load_models", lambda: (fake_detect, lambda frame, det: np.array([1.0, 0.0])))
    video = white_box_video(tmp_path)
    out = tmp_path / "artifacts"
    job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    handle_preprocess(job, Context(job=job, artifact_urls=urls))
    assert "plates" not in json.loads((out / "analysis/faces.json").read_text(encoding="utf-8"))
