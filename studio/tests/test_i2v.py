"""i2v 측정 스크립트 테스트. 모델·GPU 없이 가짜 생성기·가짜 nvidia-smi로 잠금, 인자, 측정값 JSON을 본다."""

import fcntl
import functools
import json
import subprocess
import threading

import pytest
from PIL import Image

from studio.gen import i2v


@pytest.fixture
def lock_file(tmp_path, monkeypatch):
    path = tmp_path / "gpu.lock"
    monkeypatch.setenv("CUTPICK_GPU_LOCK", str(path))
    return path


@pytest.fixture
def photo(tmp_path):
    p = tmp_path / "shot.png"
    Image.new("RGB", (768, 1024), (120, 80, 40)).save(p)
    return p


def test_frames_are_4k_plus_1():
    assert i2v.frames_for(3) == 73
    assert i2v.frames_for(5) == 121
    assert all((i2v.frames_for(s) - 1) % 4 == 0 for s in (0.1, 1, 2.5, 3, 4.2, 5))


def test_presets_are_vertical_multiples_of_32():
    for w, h in i2v.PRESETS.values():
        assert h > w and w % 32 == 0 and h % 32 == 0


def test_lock_waits_and_reports_wait(lock_file):
    """다른 프로세스(여기서는 다른 열린 파일)가 잡고 있으면 기다리고, 놓으면 잡은 뒤 기다린 시간을 준다."""
    other = open(lock_file, "a")
    fcntl.flock(other, fcntl.LOCK_EX)
    now = [0.0]
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        now[0] += s
        if len(sleeps) == 3:
            fcntl.flock(other, fcntl.LOCK_UN)

    with i2v.gpu_lock(wait=60, every=5, sleep=sleep, clock=lambda: now[0]) as held:
        assert held["waited"] == 15.0
    assert sleeps == [5, 5, 5]
    other.close()


def test_lock_gives_up_after_limit(lock_file):
    other = open(lock_file, "a")
    fcntl.flock(other, fcntl.LOCK_EX)
    now = [0.0]

    def sleep(s):
        now[0] += s

    with pytest.raises(i2v.GpuBusy):
        with i2v.gpu_lock(wait=20, every=5, sleep=sleep, clock=lambda: now[0]):
            pass
    other.close()


def test_lock_is_released_after_block(lock_file):
    with i2v.gpu_lock(wait=1, every=0.1):
        pass
    with open(lock_file, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # 놓였으면 바로 잡힌다


def test_parse_rejects_bad_args(photo, tmp_path):
    with pytest.raises(SystemExit):
        i2v.parse([str(photo), "--preset", "1080p"])
    with pytest.raises(SystemExit):
        i2v.parse([str(photo), "--seconds", "0"])
    with pytest.raises(SystemExit):
        i2v.parse([str(tmp_path / "없음.png")])
    a = i2v.parse([str(photo)])
    assert (a.preset, a.seconds, a.steps, a.offload) == ("480p", 3.0, i2v.STEPS, False)
    assert i2v.parse([str(photo), "--offload"]).offload is True
    assert i2v.parse([str(photo), "--fp8"]).fp8 is True


def test_crop_fills_target():
    out = i2v.crop(Image.new("RGB", (768, 1024)), 480, 832)
    assert out.size == (480, 832)


def test_smi_reads_number_or_none():
    ok = lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="1109\n")  # noqa: E731
    assert i2v.smi_used_mib(run=ok) == 1109

    def missing(*a, **k):
        raise FileNotFoundError

    assert i2v.smi_used_mib(run=missing) is None


def run_main(photo, tmp_path, lock_file, gen, peaks=(3 * 2**30, 2 * 2**30)):
    reads = iter([1100, 9000, 12000, 8000] + [8000] * 100)
    out = tmp_path / "out"
    code = i2v.main([str(photo), "--preset", "480p", "--seconds", "3", "--out", str(out), "--lock-wait", "1"],
                    gen=gen, lock=functools.partial(i2v.gpu_lock, every=0.1), smi=lambda: next(reads),
                    cuda_peaks=lambda: peaks)
    files = list(out.glob("*.json"))
    assert len(files) == 1
    return code, json.loads(files[0].read_text(encoding="utf-8"))


def test_main_writes_metrics_json(photo, tmp_path, lock_file):
    seen = {}

    def fake_gen(args, width, height, frames, video, times):
        with open(lock_file, "a") as f, pytest.raises(BlockingIOError):  # 생성하는 동안 잠금을 잡고 있다
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        seen.update(width=width, height=height, frames=frames)
        times.update(text_encode=10.0, load=20.0, generate=123.4)
        threading.Event().wait(1.2)  # nvidia-smi 표본이 쌓이게
        video.write_bytes(b"mp4")

    code, rec = run_main(photo, tmp_path, lock_file, fake_gen)
    assert code == 0
    assert seen == {"width": 480, "height": 832, "frames": 73}
    assert rec["ok"] is True and rec["error"] is None
    assert rec["i2v_seconds_per_clip"] == 123.4 == rec["generate_seconds"]
    assert rec["i2v_peak_vram_gib"] == 3.0 and rec["i2v_peak_vram_pass"] is True
    assert rec["torch_peak_allocated_gib"] == 2.0
    assert rec["lock_wait_seconds"] == 0.0
    assert rec["smi_baseline_mib"] == 1100 and rec["smi_peak_mib"] >= 9000
    assert (rec["preset"], rec["fps"], rec["frames"], rec["steps"]) == ("480p", 24, 73, i2v.STEPS)
    assert (rec["offload"], rec["fp8"]) == (False, False)
    assert rec["video"].endswith("-480p-3s.mp4") and rec["revision"] == i2v.REVISION
    for k in ("load_seconds", "text_encode_seconds", "total_seconds", "peak_rss_gib", "seconds", "width", "height"):
        assert k in rec


def test_main_records_failure(photo, tmp_path, lock_file):
    def oom(args, width, height, frames, video, times):
        times["text_encode"] = 5.0
        raise MemoryError("시스템 메모리 부족")

    code, rec = run_main(photo, tmp_path, lock_file, oom, peaks=(16 * 2**30, 15 * 2**30))
    assert code == 1
    assert rec["ok"] is False and rec["video"] is None
    assert rec["error"].startswith("MemoryError")
    assert rec["i2v_seconds_per_clip"] is None
    assert rec["i2v_peak_vram_pass"] is False


def test_main_records_lock_timeout(photo, tmp_path, lock_file):
    other = open(lock_file, "a")
    fcntl.flock(other, fcntl.LOCK_EX)
    called = []
    code, rec = run_main(photo, tmp_path, lock_file, lambda *a: called.append(a))
    other.close()
    assert code == 1 and not called
    assert rec["error"].startswith("GpuBusy")
