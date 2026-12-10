"""작업자 음성 모듈 테스트. 모델이 없으면 None, 실제 모델 테스트는 모델·onnxruntime이 있을 때만 돈다."""

import wave

import pytest

from tts import voice


def test_load_voice_returns_none_without_model(tmp_path):
    assert voice.load_voice(tmp_path) is None


def test_real_voice_reads_mixed_text(tmp_path):
    pytest.importorskip("onnxruntime")
    if not all((voice.MODEL_DIR / name).is_file() for name in voice.MODEL_FILES):
        pytest.skip("음성 모델 파일이 없다(worker/scripts/fetch_tts.sh)")
    v = voice.load_voice()
    assert v is not None
    text = "CutPick으로 9:16 숏폼을 3분 만에"
    secs = v.seconds(text)
    assert 1 <= secs <= 8
    assert v.seconds(text) == secs
    out = v.synth(text, tmp_path / "a.wav")
    with wave.open(str(out)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        assert w.getnframes() / w.getframerate() == pytest.approx(secs, abs=0.05)
    assert voice.load_voice() is v
