"""음성 엔진 실행 장치 고르기 테스트. onnxruntime을 가짜로 바꿔 GPU 없이 돈다."""

from types import SimpleNamespace

import pytest

pytest.importorskip("onnxruntime")
from tts import supertonic  # noqa: E402


def _fake_ort(available, calls, preload=True, preload_error=None):
    def get_available_providers():
        calls.append("providers")
        return available

    ort = SimpleNamespace(get_available_providers=get_available_providers)
    if preload:

        def preload_dlls():
            calls.append("preload")
            if preload_error:
                raise preload_error

        ort.preload_dlls = preload_dlls
    return ort


def test_uses_cuda_then_cpu_when_cuda_available(monkeypatch):
    calls = []
    available = ["TensorrtExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"]
    monkeypatch.setattr(supertonic, "ort", _fake_ort(available, calls))
    assert supertonic.select_providers() == ["CUDAExecutionProvider", "CPUExecutionProvider"]
    assert calls == ["preload", "providers"]


def test_uses_cpu_only_without_cuda_or_preload(monkeypatch):
    # 맥(CPU 빌드): preload_dlls도 CUDA도 없다
    calls = []
    monkeypatch.setattr(supertonic, "ort", _fake_ort(["CPUExecutionProvider"], calls, preload=False))
    assert supertonic.select_providers() == ["CPUExecutionProvider"]
    assert calls == ["providers"]


def test_preload_failure_does_not_stop_selection(monkeypatch):
    calls = []
    fake = _fake_ort(["CPUExecutionProvider"], calls, preload_error=OSError("no cudnn"))
    monkeypatch.setattr(supertonic, "ort", fake)
    assert supertonic.select_providers() == ["CPUExecutionProvider"]
    assert calls == ["preload", "providers"]
