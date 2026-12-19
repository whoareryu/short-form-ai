"""Qwen3-TTS 엔진 테스트. 합성 서버는 가짜 프로세스로 대신한다(실제 모델은 전용 venv·모델이 있을 때만)."""

import io
import json
import numpy as np
import pytest

from tts import qwen, voice


class _FakeServer:
    """qwen3/server.py와 같은 줄 단위 JSON을 주고받는다. 소리는 시드로 정해진다(같은 시드 → 같은 소리)."""

    def __init__(self, log, die_after=None):
        self.log, self.die_after = log, die_after
        self.stdout = io.StringIO(json.dumps({"ready": True, "sample_rate": 1000}) + "\n")
        self.stdin = self
        self.code = None

    def write(self, line):
        if self.code is not None:
            raise BrokenPipeError
        req = json.loads(line)
        self.log.append(req)
        n = 500 + req["seed"] % 500
        np.save(req["out"], np.random.default_rng(req["seed"]).uniform(-0.5, 0.5, n).astype("float32"))
        self.reply({"ok": True, "sample_rate": 1000})
        if self.die_after is not None and len(self.log) >= self.die_after:
            self.code = 0  # 쉬다 끝난 서버

    def reply(self, msg):
        pos = self.stdout.tell()
        self.stdout.seek(0, io.SEEK_END)
        self.stdout.write(json.dumps(msg) + "\n")
        self.stdout.seek(pos)

    def flush(self):
        pass

    def close(self):
        self.code = 0

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code or 0


def _engine(tmp_path, log, started, **kw):
    def popen(cmd, **_):
        started.append(cmd)
        return _FakeServer(log, **kw)

    return qwen.QwenEngine(tmp_path, tmp_path / "python", popen=popen)


def test_engine_starts_server_once_and_reuses_it(tmp_path):
    log, started = [], []
    engine = _engine(tmp_path, log, started)
    v = voice.Voice(engine, "Sohee", 1.0)
    v.seconds("첫 문장")
    v.seconds("둘째 문장")
    assert len(started) == 1 and [r["text"] for r in log] == ["첫 문장", "둘째 문장"]
    assert {r["speaker"] for r in log} == {"Sohee"} and {r["language"] for r in log} == {"Korean"}
    assert engine.sample_rate == 1000


def test_reel_style_adds_speed_instruction(tmp_path):
    log, started = [], []
    engine = _engine(tmp_path, log, started)
    engine("문장", "ko", "Sohee-fast", 8, 1.0)
    engine("문장", "ko", "Sohee", 8, 1.0)
    assert [r["speaker"] for r in log] == ["Sohee", "Sohee"]
    assert log[0]["instruct"] == qwen.STYLES["Sohee-fast"]["instruct"] and log[1]["instruct"] is None


def test_seed_comes_from_numpy_random_so_seeding_repeats_take(tmp_path):
    log, started = [], []
    engine = _engine(tmp_path, log, started)
    np.random.seed(7)
    a, _ = engine("같은 문장", "ko", "Sohee", 8, 1.0)
    np.random.seed(7)
    b, _ = engine("같은 문장", "ko", "Sohee", 8, 1.0)
    np.random.seed(8)
    c, _ = engine("같은 문장", "ko", "Sohee", 8, 1.0)
    assert np.array_equal(a, b) and not np.array_equal(a, c)
    assert log[0]["seed"] == log[1]["seed"] != log[2]["seed"]


def test_engine_restarts_server_that_exited_while_idle(tmp_path):
    log, started = [], []
    engine = _engine(tmp_path, log, started, die_after=1)
    engine("하나", "ko", "Sohee", 8, 1.0)
    engine("둘", "ko", "Sohee", 8, 1.0)
    assert len(started) == 2


def test_failed_sentence_raises(tmp_path):
    class Failing(_FakeServer):
        def write(self, line):
            self.reply({"ok": False, "error": "CUDA out of memory"})

    engine = qwen.QwenEngine(tmp_path, tmp_path / "python", popen=lambda cmd, **_: Failing([]))
    with pytest.raises(qwen.QwenError, match="out of memory"):
        engine("문장", "ko", "Sohee", 8, 1.0)


def test_server_env_drops_worker_cuda_library_path(tmp_path, monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/worker/.venv/nvidia")
    seen = {}

    def popen(cmd, env=None, **_):
        seen["env"] = env
        return _FakeServer([])

    qwen.QwenEngine(tmp_path, tmp_path / "python", popen=popen)("문장", "ko", "Sohee", 8, 1.0)
    assert "LD_LIBRARY_PATH" not in seen["env"]


def test_atempo_shortens_without_changing_rate():
    sr = 24000
    wav = np.sin(np.arange(sr * 2) * 2 * np.pi * 220 / sr).astype("float32") * 0.3
    fast = qwen.atempo(wav, sr, 1.25)
    assert len(fast) / sr == pytest.approx(2 / 1.25, abs=0.03)
    assert qwen.atempo(wav, sr, 1.0) is wav


def test_load_voice_needs_venv_python_for_qwen(tmp_path):
    for name in qwen.MODEL_FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"")
    if qwen.PYTHON.is_file():
        assert voice.load_voice(tmp_path, engine="qwen") is not None  # 서버는 첫 문장 때 띄운다
    else:
        assert voice.load_voice(tmp_path, engine="qwen") is None
    assert not qwen.ready(tmp_path, tmp_path / "없는 python")


@pytest.mark.skipif(not qwen.ready(), reason="Qwen 전용 venv·모델이 없다(worker/scripts/fetch_qwen_tts.sh)")
def test_real_qwen_repeats_take_with_same_seed(tmp_path):
    """실제 모델: 시드가 같으면 같은 소리(설명 릴스 재현성). GPU를 쓰므로 잠금 안에서."""
    from runner.gpu_lock import gpu_lock

    engine = qwen.QwenEngine()
    try:
        with gpu_lock():
            out = []
            for _ in range(2):
                np.random.seed(11)
                out.append(engine("컷픽이 장면을 골라 줘요.", "ko", "Sohee", 8, 1.0)[0])
    finally:
        engine.close()
    assert np.array_equal(out[0], out[1])
    assert 0.8 < out[0].shape[1] / engine.sample_rate < 5

