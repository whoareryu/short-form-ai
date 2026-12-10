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


class _FakeEngine:
    sample_rate = 1000

    def __init__(self):
        self.calls = []

    def __call__(self, text, lang, style, steps, speed):
        import numpy as np

        self.calls.append(text)
        return np.zeros((1, 5000), dtype="float32"), [1.0]


def test_strip_unsupported_removes_chars_outside_bmp():
    assert voice.strip_unsupported("🀄 마작") == "마작"
    assert voice.strip_unsupported("🆕 신메뉴 출시") == "신메뉴 출시"
    assert voice.strip_unsupported("A🈚B") == "AB"
    assert voice.strip_unsupported("🆕") == ""
    assert voice.strip_unsupported("안녕 9:16") == "안녕 9:16"


def test_text_without_speakable_chars_is_short_silence_and_consistent(tmp_path):
    engine = _FakeEngine()
    v = voice.Voice(engine, None)
    assert v.seconds("🆕") == voice.SILENCE_SECONDS
    out = v.synth("🆕", tmp_path / "s.wav")
    with wave.open(str(out)) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(voice.SILENCE_SECONDS, abs=0.01)
    assert engine.calls == []


def test_engine_gets_filtered_text():
    engine = _FakeEngine()
    voice.Voice(engine, None).seconds("🆕 신메뉴")
    assert engine.calls == ["신메뉴"]


def test_cache_is_lru_with_64_sentences():
    engine = _FakeEngine()
    v = voice.Voice(engine, None)
    for i in range(64):
        v.seconds(f"문장 {i}")
    v.seconds("문장 0")  # 가장 오래된 것을 다시 써서 최근으로 올린다
    v.seconds("문장 64")  # 65번째: 가장 오래된 것은 이제 문장 1
    assert len(v._cache) == 64
    assert "문장 1" not in v._cache and "문장 0" in v._cache and "문장 64" in v._cache
    n = len(engine.calls)
    v.seconds("문장 0")
    assert len(engine.calls) == n


def test_real_voice_reads_text_with_emoji(tmp_path):
    pytest.importorskip("onnxruntime")
    if not all((voice.MODEL_DIR / name).is_file() for name in voice.MODEL_FILES):
        pytest.skip("음성 모델 파일이 없다(worker/scripts/fetch_tts.sh)")
    v = voice.load_voice()
    for text in ("🆕 신메뉴 출시", "🀄 마작 클럽 오픈"):
        assert v.seconds(text) >= 1
        out = v.synth(text, tmp_path / "e.wav")
        with wave.open(str(out)) as w:
            assert w.getnframes() / w.getframerate() == pytest.approx(v.seconds(text), abs=0.05)
    assert v.seconds("🆕") == voice.SILENCE_SECONDS
