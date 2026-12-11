"""받아쓰기 고르기(CUTPICK_STT_BACKEND)와 faster-whisper 결과 변환 테스트. 가짜 WhisperModel로 돈다."""

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from stt import faster, whisper
from stt.whisper import SttSegment, Word, default_transcriber

FAKE_WAV = Path("audio.wav")


def seg(start, end, text, words=(), avg_logprob=-0.2, no_speech_prob=0.01, compression_ratio=1.2):
    words = [SimpleNamespace(start=a, end=b, word=w, probability=0.9) for a, b, w in words]
    return SimpleNamespace(start=start, end=end, text=text, words=words, avg_logprob=avg_logprob,
                           no_speech_prob=no_speech_prob, compression_ratio=compression_ratio)


class FakeModel:
    """faster_whisper.WhisperModel 흉내. transcribe는 (지연 생성기, info)를 돌려준다."""

    def __init__(self, segments):
        self.segments = segments
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append((audio, kw))
        return (s for s in self.segments), SimpleNamespace(language="ko")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("CUTPICK_STT_BACKEND", raising=False)
    monkeypatch.delenv("CUTPICK_STT_MODEL", raising=False)
    default_transcriber.cache_clear()
    yield
    default_transcriber.cache_clear()


def fake_load(monkeypatch, model):
    loads = []

    def load(name, device, compute_type):
        loads.append((name, device, compute_type))
        return model

    monkeypatch.setattr(faster, "_load", load)
    return loads


def test_faster_result_has_mlx_shape_and_drops_non_speech(monkeypatch):
    model = FakeModel([
        seg(0.5, 2.0, " 안녕하세요", [(0.5, 1.0, " 안녕"), (1.0, 2.0, "하세요")]),
        seg(3.0, 6.0, " 음악", no_speech_prob=0.9, avg_logprob=-1.5),  # 말 아님
        seg(7.0, 8.0, " 반복", compression_ratio=3.0),  # 같은 말 되풀이
        seg(9.0, 10.0, " 반갑습니다", [(9.0, 10.0, " 반갑습니다")]),
    ])
    loads = fake_load(monkeypatch, model)
    transcribe = faster.faster_transcriber("small", "cpu", "int8")
    assert transcribe(FAKE_WAV) == [
        SttSegment("s0", 0.5, 2.0, "안녕하세요", [Word(0.5, 1.0, "안녕"), Word(1.0, 2.0, "하세요")]),
        SttSegment("s1", 9.0, 10.0, "반갑습니다", [Word(9.0, 10.0, "반갑습니다")]),
    ]
    assert model.calls == [("audio.wav", {"language": "ko", "word_timestamps": True,
                                          "condition_on_previous_text": False, "vad_filter": True})]
    transcribe(FAKE_WAV)
    assert loads == [("small", "cpu", "int8")]  # 모델은 한 번만 올린다


def test_faster_segment_without_words(monkeypatch):
    s = seg(0.0, 1.0, "말")
    s.words = None  # word_timestamps가 꺼진 결과 모양
    fake_load(monkeypatch, FakeModel([s]))
    assert faster.faster_transcriber("small", "cpu", "int8")(FAKE_WAV) == [SttSegment("s0", 0.0, 1.0, "말", [])]


def test_model_path_prefers_fetched_folder(monkeypatch, tmp_path):
    (tmp_path / "small").mkdir()
    monkeypatch.setattr(faster, "MODELS_DIR", tmp_path)
    assert faster._model_path("small") == str(tmp_path / "small")
    assert faster._model_path("large-v3-turbo") == "large-v3-turbo"


def test_auto_picks_mlx_when_installed(monkeypatch):
    monkeypatch.setattr(whisper, "_has_mlx", lambda: True)
    picked = []
    monkeypatch.setattr(whisper, "mlx_transcriber", lambda model: picked.append(model) or "mlx")
    assert default_transcriber() == "mlx"
    assert default_transcriber() == "mlx"  # 한 번만 만든다
    assert picked == [whisper.DEFAULT_MODEL]


@pytest.mark.parametrize(("cuda", "line"), [(1, ("large-v3-turbo", "cuda", "float16")),
                                            (0, ("large-v3-turbo", "cpu", "int8"))])
def test_auto_without_mlx_picks_faster_line_by_cuda(monkeypatch, cuda, line):
    monkeypatch.setattr(whisper, "_has_mlx", lambda: False)
    monkeypatch.setattr(faster, "cuda_device_count", lambda: cuda)
    loads = fake_load(monkeypatch, FakeModel([]))
    default_transcriber()(FAKE_WAV)
    assert loads == [line]


def test_explicit_faster_and_model_override(monkeypatch):
    monkeypatch.setenv("CUTPICK_STT_BACKEND", "faster")
    monkeypatch.setenv("CUTPICK_STT_MODEL", "small")
    monkeypatch.setattr(whisper, "_has_mlx", lambda: True)  # 맥에서도 명시하면 faster
    monkeypatch.setattr(faster, "cuda_device_count", lambda: 0)
    loads = fake_load(monkeypatch, FakeModel([]))
    default_transcriber()(FAKE_WAV)
    assert loads == [("small", "cpu", "int8")]


def test_unknown_backend_fails(monkeypatch):
    monkeypatch.setenv("CUTPICK_STT_BACKEND", "whisperx")
    with pytest.raises(ValueError, match="whisperx"):
        default_transcriber()


def test_gpu_load_failure_fails_job_instead_of_cpu(monkeypatch):
    monkeypatch.setattr(whisper, "_has_mlx", lambda: False)
    monkeypatch.setattr(faster, "cuda_device_count", lambda: 1)
    loads = []

    def load(name, device, compute_type):
        loads.append(device)
        raise RuntimeError("Unable to load libcudnn_ops.so.9")

    monkeypatch.setattr(faster, "_load", load)
    with pytest.raises(RuntimeError, match="cudnn"):
        default_transcriber()(FAKE_WAV)
    assert loads == ["cuda"]  # CPU로 다시 올리지 않는다


# --- 실제 모델(scripts/fetch_whisper.sh로 받은 small)이 있을 때만 ---

@pytest.mark.skipif(not (faster.MODELS_DIR / "small" / "model.bin").exists() or shutil.which("ffmpeg") is None,
                    reason="faster-whisper small 모델이나 ffmpeg 없음")
def test_real_small_model_on_tone(tmp_path):
    pytest.importorskip("faster_whisper")
    wav = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-ac", "1",
                    "-ar", "16000", str(wav)], check=True)
    segs = faster.faster_transcriber("small", "cpu", "int8")(wav)
    assert all(isinstance(s, SttSegment) and s.start <= s.end for s in segs)
