"""분석 결과 캐시 테스트: 적중·미적중, 버전이 바뀌면 무효, 용량 상한, 깨진 항목, 만료, 처리기에서 두 번째 처리가 계산을 건너뛰는지."""

import json
import logging
import multiprocessing as mp
import os
import random
import shutil
import stat
import subprocess
import time

import numpy as np
import pytest

from faces.models import Det
from runner import analysis_cache
from runner.analysis_cache import MANIFEST, AnalysisCache, cached, code_id, default_cache
from runner.handlers import analyze, preprocess
from runner.handlers.analyze import handle_analyze
from runner.handlers.preprocess import handle_preprocess
from runner.jobs import Context, Job
from stt.whisper import SttSegment, Word

DAY = 86400.0


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def make(tmp_path, max_bytes=10**6, max_age=7 * DAY, clock=None):
    return AnalysisCache(tmp_path / "c", max_bytes, max_age, clock or Clock())


def test_hit_returns_same_bytes_and_miss_is_none(tmp_path):
    cache = make(tmp_path)
    key = cache.key("stt", "a" * 64, "v1")
    assert cache.get(key) is None
    cache.put(key, {"analysis/stt.json": b'{"x": 1}', "persons/p1.jpg": b"\xff\xd8"})
    assert cache.get(key) == {"analysis/stt.json": b'{"x": 1}', "persons/p1.jpg": b"\xff\xd8"}


def test_key_changes_with_stage_source_and_version(tmp_path):
    k = AnalysisCache.key
    keys = {k("stt", "a", "v1"), k("faces", "a", "v1"), k("stt", "b", "v1"), k("stt", "a", "v2")}
    assert len(keys) == 4


def test_expired_entry_is_removed_and_hit_does_not_extend_life(tmp_path):
    clock = Clock()
    cache = make(tmp_path, clock=clock)
    key = cache.key("stt", "a", "v")
    cache.put(key, {"f": b"1"})
    clock.t += 6 * DAY
    assert cache.get(key) == {"f": b"1"}  # 적중해도 만든 시각은 그대로다
    clock.t += 2 * DAY  # 만든 지 8일
    assert cache.get(key) is None
    assert not (cache.root / key).exists()


def test_put_sweeps_expired_entries(tmp_path):
    clock = Clock()
    cache = make(tmp_path, clock=clock)
    old = cache.key("stt", "old", "v")
    cache.put(old, {"f": b"1"})
    clock.t += 8 * DAY
    cache.put(cache.key("stt", "new", "v"), {"f": b"2"})
    assert not (cache.root / old).exists()


def test_capacity_removes_oldest_first(tmp_path):
    clock = Clock()
    cache = make(tmp_path, max_bytes=2500, clock=clock)
    keys = []
    for i in range(4):  # 항목마다 파일 1000바이트 + manifest
        keys.append(cache.key("stt", str(i), "v"))
        cache.put(keys[-1], {"f": bytes([i]) * 1000})
        clock.t += 1
    assert [cache.get(k) is not None for k in keys] == [False, False, True, True]
    total = sum(f.stat().st_size for d in cache.root.iterdir() for f in d.iterdir())
    assert total <= 2500


@pytest.mark.parametrize("damage", ["truncate", "manifest", "missing", "other_key"])
def test_broken_entry_is_removed_and_reads_as_miss(tmp_path, damage):
    cache = make(tmp_path)
    key = cache.key("stt", "a", "v")
    cache.put(key, {"f": b"hello world"})
    entry = cache.root / key
    data = next(p for p in entry.iterdir() if p.name != MANIFEST)
    if damage == "truncate":
        data.write_bytes(b"hello")
    elif damage == "manifest":
        (entry / MANIFEST).write_text("{not json")
    elif damage == "missing":
        data.unlink()
    else:  # 다른 키의 항목이 이 이름에 있다
        shutil.copytree(entry, cache.root / "x")
        entry = cache.root / "x"
        key = "x"
    assert cache.get(key) is None
    assert not entry.exists()


def test_write_failure_does_not_raise(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("파일이라 폴더를 만들 수 없다")
    cache = AnalysisCache(blocker / "c", 10**6, DAY)
    cache.put(cache.key("stt", "a", "v"), {"f": b"1"})  # 경고만 남긴다
    assert cache.get(cache.key("stt", "a", "v")) is None


def test_default_cache_settings(monkeypatch, analysis_cache_dir):
    cache = default_cache()
    assert cache.root == analysis_cache_dir
    assert cache.max_bytes == 200 * 1024 * 1024 and cache.max_age == 7 * DAY
    monkeypatch.setenv("CUTPICK_ANALYSIS_CACHE_DAYS", "30")
    assert default_cache().max_age == 14 * DAY  # R2 원본 수명(14일)을 넘기지 못한다
    monkeypatch.setenv("CUTPICK_ANALYSIS_CACHE_MB", "0")
    assert default_cache() is None


def test_cached_skips_cache_without_version(tmp_path, analysis_cache_dir):
    src = tmp_path / "src"
    src.write_bytes(b"video")
    calls = []
    compute = lambda: calls.append(1) or {"f": b"1"}  # noqa: E731
    cached("stt", src, lambda: None, compute)
    cached("stt", src, lambda: None, compute)
    assert len(calls) == 2 and not analysis_cache_dir.exists()


def test_cached_keys_on_source_content(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"same")
    b.write_bytes(b"same")
    calls = []
    compute = lambda: calls.append(1) or {"f": str(len(calls)).encode()}  # noqa: E731
    assert cached("stt", a, lambda: "v", compute) == {"f": b"1"}
    assert cached("stt", b, lambda: "v", compute) == {"f": b"1"}  # 이름이 달라도 내용이 같으면 적중
    b.write_bytes(b"different")
    assert cached("stt", b, lambda: "v", compute) == {"f": b"2"}


def test_cached_key_includes_tool_versions(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.write_bytes(b"video")
    calls = []
    compute = lambda: calls.append(1) or {"f": b"1"}  # noqa: E731
    cached("stt", src, lambda: "v", compute)
    monkeypatch.setattr(analysis_cache, "tool_versions", lambda: "ffmpeg version 99")  # ffmpeg·numpy·Pillow가 바뀌었다
    cached("stt", src, lambda: "v", compute)
    assert len(calls) == 2


def test_tool_versions_has_ffmpeg_numpy_pillow():
    text = analysis_cache.tool_versions()
    assert "numpy=" in text and "pillow=" in text
    if shutil.which("ffmpeg"):
        assert text.startswith("ffmpeg version")


def test_cache_side_errors_fall_back_to_compute(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.write_bytes(b"video")

    def broken_version():
        raise FileNotFoundError("코드 파일이 없다")

    assert cached("stt", src, broken_version, lambda: {"f": b"1"}) == {"f": b"1"}

    def broken_get(self, key):
        raise RuntimeError("읽기 실패")

    monkeypatch.setattr(AnalysisCache, "get", broken_get)
    assert cached("stt", src, lambda: "v", lambda: {"f": b"2"}) == {"f": b"2"}

    def broken_put(self, key, files):
        raise RuntimeError("쓰기 실패")

    monkeypatch.setattr(AnalysisCache, "get", lambda self, key: None)
    monkeypatch.setattr(AnalysisCache, "put", broken_put)
    assert cached("stt", src, lambda: "v", lambda: {"f": b"3"}) == {"f": b"3"}


def test_compute_error_propagates_once(tmp_path):
    src = tmp_path / "src"
    src.write_bytes(b"video")
    calls = []

    def compute():
        calls.append(1)
        raise ValueError("계산 실패")

    with pytest.raises(ValueError):
        cached("stt", src, lambda: "v", compute)
    assert len(calls) == 1  # 계산 실패를 캐시 실패로 보고 다시 돌리지 않는다


def test_sweep_error_does_not_reach_put_caller(tmp_path, monkeypatch):
    cache = make(tmp_path)

    def boom():
        raise OSError("정리 실패")

    monkeypatch.setattr(cache, "sweep", boom)
    key = cache.key("stt", "a", "v")
    cache.put(key, {"f": b"1"})
    assert cache.get(key) == {"f": b"1"}


def test_sweep_removes_only_stale_tmp_dirs(tmp_path):
    cache = make(tmp_path)
    cache.root.mkdir(parents=True)
    old, new = cache.root / ".tmp-old", cache.root / ".tmp-new"
    old.mkdir()
    new.mkdir()
    past = time.time() - analysis_cache.TMP_STALE_SECONDS - 10
    os.utime(old, (past, past))
    cache.sweep()
    assert not old.exists() and new.exists()  # 쓰는 중일 수 있는 새 임시 폴더는 남긴다


def test_remove_ignores_races(tmp_path):
    AnalysisCache._remove(tmp_path / "없음")  # 이미 지워졌다
    (tmp_path / "d").mkdir()
    AnalysisCache._remove(tmp_path / "d")
    assert not (tmp_path / "d").exists()


def test_root_dir_is_private(tmp_path):
    cache = make(tmp_path)
    cache.root.mkdir(mode=0o755)
    os.chmod(cache.root, 0o755)  # 이미 있던 폴더
    cache.put(cache.key("stt", "a", "v"), {"f": b"1"})
    assert stat.S_IMODE(cache.root.stat().st_mode) == 0o700


@pytest.mark.parametrize("value", ["abc", "nan", "inf", "1e999x"])
def test_bad_settings_warn_and_use_defaults(monkeypatch, caplog, value):
    monkeypatch.setenv("CUTPICK_ANALYSIS_CACHE_MB", value)
    monkeypatch.setenv("CUTPICK_ANALYSIS_CACHE_DAYS", value)
    with caplog.at_level(logging.WARNING, logger="runner.analysis_cache"):
        cache = default_cache()
    assert cache.max_bytes == 200 * 1024 * 1024 and cache.max_age == 7 * DAY
    assert "CUTPICK_ANALYSIS_CACHE_MB" in caplog.text and "CUTPICK_ANALYSIS_CACHE_DAYS" in caplog.text


def _race(root, seed):
    """같은 키 몇 개를 두고 get·put을 섞어 부른다. 작은 상한이라 지우기가 자주 겹친다."""
    rnd = random.Random(seed)
    cache = AnalysisCache(root, 2000, 3600)
    errors, wrong = [], 0
    for _ in range(150):
        key = cache.key("s", str(rnd.randint(0, 5)), "v")
        payload = {"a": (key * 20).encode(), "b": key.encode()}
        try:
            hit = cache.get(key)
            if hit is None:
                cache.put(key, payload)
            elif hit != payload:
                wrong += 1
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
    return errors, wrong


def test_concurrent_processes_never_raise_or_read_wrong_data(tmp_path):
    root = tmp_path / "c"
    with mp.get_context("spawn").Pool(8) as pool:
        results = pool.starmap(_race, [(root, seed) for seed in range(8)])
    assert [e for errors, _ in results for e in errors] == []
    assert sum(wrong for _, wrong in results) == 0


def test_code_id_follows_file_content(tmp_path, monkeypatch):
    (tmp_path / "m.py").write_text("A = 1")
    monkeypatch.setattr(analysis_cache, "WORKER_DIR", tmp_path)
    before = code_id("m.py")
    (tmp_path / "m.py").write_text("A = 2")
    assert code_id("m.py") != before


# --- 처리기: 두 번째 처리에서 계산을 건너뛴다 ---

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")


def counting_transcriber(cache_id="fake-stt:1"):
    calls = []

    def transcribe(path):
        calls.append(path)
        return [SttSegment("x", 0.5, 2.0, "안녕하세요", [Word(0.5, 1.0, "안녕"), Word(1.0, 2.0, "하세요")]),
                SttSegment("y", 2.5, 3.9, "반갑습니다", [Word(2.5, 3.9, "반갑습니다")])]

    transcribe.cache_id = cache_id
    return transcribe, calls


def run_analyze(video, out, transcribe):
    job = Job(job_id="j1", project_id="p1", kind="analyze", attempt=1, payload={"media_kind": "speech"},
              source_url=video.as_uri())
    urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
    return handle_analyze(job, Context(job=job, artifact_urls=urls), transcribe=transcribe)


@needs_ffmpeg
def test_analyze_second_run_skips_transcribe_with_same_result(make_video, tmp_path):
    video = make_video(4)
    transcribe, calls = counting_transcriber()
    first = run_analyze(video, tmp_path / "o1", transcribe)
    second = run_analyze(video, tmp_path / "o2", transcribe)
    assert len(calls) == 1
    assert second == first and first["transcript"][0]["text"] == "안녕하세요"
    stt = "analysis/stt.json"
    assert (tmp_path / "o2" / stt).read_bytes() == (tmp_path / "o1" / stt).read_bytes()


@needs_ffmpeg
def test_analyze_recomputes_when_model_or_code_changes(make_video, tmp_path, monkeypatch):
    video = make_video(4)
    transcribe, calls = counting_transcriber("fake-stt:1")
    run_analyze(video, tmp_path / "o1", transcribe)
    other, other_calls = counting_transcriber("fake-stt:2")  # 모델이 바뀌었다
    run_analyze(video, tmp_path / "o2", other)
    assert len(calls) == 1 and len(other_calls) == 1
    monkeypatch.setattr(analyze, "code_id", lambda *paths: "changed")  # 코드가 바뀌었다
    run_analyze(video, tmp_path / "o3", transcribe)
    assert len(calls) == 2


@needs_ffmpeg
def test_analyze_recomputes_after_broken_entry(make_video, tmp_path, analysis_cache_dir):
    video = make_video(4)
    transcribe, calls = counting_transcriber()
    first = run_analyze(video, tmp_path / "o1", transcribe)
    for f in analysis_cache_dir.rglob("*"):
        if f.is_file() and f.name != MANIFEST:
            f.write_bytes(b"broken")
    assert run_analyze(video, tmp_path / "o2", transcribe) == first
    assert len(calls) == 2


@needs_ffmpeg
def test_analyze_without_cache_id_does_not_cache(make_video, tmp_path, analysis_cache_dir):
    video = make_video(4)
    transcribe, calls = counting_transcriber()
    del transcribe.cache_id
    run_analyze(video, tmp_path / "o1", transcribe)
    run_analyze(video, tmp_path / "o2", transcribe)
    assert len(calls) == 2 and not analysis_cache_dir.exists()


def box_video(tmp_path):
    out = tmp_path / "face.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "color=c=black:s=320x180:r=10:d=3,drawbox=x=100:y=60:w=60:h=60:color=white:t=fill",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out)],
                   check=True, capture_output=True)
    return out


@needs_ffmpeg
def test_preprocess_second_run_skips_face_scan_with_same_outputs(tmp_path, monkeypatch):
    scans = []

    def detect(frame):
        scans.append(1)
        ys, xs = np.nonzero(frame[:, :, 0] > 200)
        if len(xs) == 0:
            return []
        return [Det(float(xs.min()), float(ys.min()), float(xs.max() - xs.min() + 1),
                    float(ys.max() - ys.min() + 1), 0.9)]

    detect.cache_id = "fake-faces:1"
    monkeypatch.setattr(preprocess, "load_models", lambda: (detect, lambda frame, det: np.array([1.0, 0.0])))
    monkeypatch.setattr(preprocess.face_models, "MODEL_DIR", tmp_path / "no-models")
    video = box_video(tmp_path)

    def run(out):
        job = Job(job_id="j1", project_id="p1", kind="preprocess", attempt=1, payload={}, source_url=video.as_uri())
        urls = lambda put, get: {"put": {n: (out / n).as_uri() for n in put}, "get": {}}  # noqa: E731
        return handle_preprocess(job, Context(job=job, artifact_urls=urls))

    first = run(tmp_path / "o1")
    n = len(scans)
    second = run(tmp_path / "o2")
    assert n > 0 and len(scans) == n  # 두 번째는 프레임을 보지 않는다
    assert second == first and first["persons"] == [{"person_id": "p1", "thumbnail_name": "persons/p1.jpg",
                                                     "tracks": [{"track_id": "t1", "thumbnail_name": "tracks/t1.jpg"}]}]
    for name in ("persons/p1.jpg", "tracks/t1.jpg", "analysis/faces.json"):  # 캐시 적중에도 트랙 썸네일을 올린다
        assert (tmp_path / "o2" / name).read_bytes() == (tmp_path / "o1" / name).read_bytes()
    assert json.loads((tmp_path / "o2" / "analysis/faces.json").read_text())["tracks"][0]["person_id"] == "p1"

    weights = tmp_path / "no-models"  # 모델 가중치가 바뀌면 다시 찾는다
    weights.mkdir()
    (weights / preprocess.face_models.SFACE).write_bytes(b"new weights")
    run(tmp_path / "o3")
    assert len(scans) == 2 * n
    run(tmp_path / "o4")
    assert len(scans) == 2 * n  # 같은 가중치면 다시 적중
    monkeypatch.setattr(preprocess, "code_id", lambda *paths: "changed")  # 코드가 바뀌었다
    run(tmp_path / "o5")
    assert len(scans) == 3 * n
    detect.cache_id = "fake-faces:2"  # 검출 경로·라이브러리가 바뀌었다
    run(tmp_path / "o6")
    assert len(scans) == 4 * n

    def detect_plates(frame):
        return []

    detect_plates.cache_id = "plates:cpu"  # 번호판 모델을 설치했다: 번호판 없이 만든 항목을 쓰지 않는다
    monkeypatch.setattr(preprocess, "load_plate_detector", lambda: detect_plates)
    run(tmp_path / "o7")
    assert len(scans) == 5 * n
    assert json.loads((tmp_path / "o7" / "analysis/faces.json").read_text())["plates"] == []
    run(tmp_path / "o8")
    assert len(scans) == 5 * n
    (weights / preprocess.plate_models.PLATE_MODEL).write_bytes(b"plate weights")  # 번호판 가중치가 바뀌었다
    run(tmp_path / "o9")
    assert len(scans) == 6 * n
    detect_plates.cache_id = "plates:gpu"  # 실행 경로가 바뀌었다
    run(tmp_path / "o10")
    assert len(scans) == 7 * n
    del detect_plates.cache_id  # 가짜 번호판 검출기는 캐시를 쓰지 않는다
    run(tmp_path / "o11")
    run(tmp_path / "o12")
    assert len(scans) == 9 * n


def test_faces_code_covers_imported_helpers():
    # faces/video.py가 회전·HDR 판정과 TO_SDR을 가져오는 파일
    assert {"media/probe.py", "render/compose.py", "faces/plates.py"} <= set(preprocess.FACES_CODE)
    assert code_id(*preprocess.FACES_CODE)  # 모두 실제로 있는 파일
    # 인물 목록(tracks 포함)을 만드는 파일이 바뀌면 예전 persons.json 캐시(tracks 없음)를 쓰지 않는다
    assert {"faces/persons.py", "runner/handlers/preprocess.py"} <= set(preprocess.FACES_CODE)
