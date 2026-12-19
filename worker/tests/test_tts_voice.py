"""작업자 음성 모듈 테스트. 모델이 없으면 None, 실제 모델 테스트는 모델·onnxruntime이 있을 때만 돈다."""

import wave

import pytest

from tts import qwen, voice


def test_load_voice_returns_none_without_model(tmp_path):
    assert voice.load_voice(tmp_path) is None


def test_load_voice_returns_none_without_model_for_each_engine(tmp_path):
    for engine in voice.VOICES:
        assert voice.load_voice(tmp_path, engine=engine) is None
        assert voice.load_reel_voice(tmp_path, engine=engine) is None


def test_default_engine_is_qwen_sohee():
    """사용자 결정 2026-12-19: 서비스·릴스 음성은 Qwen3-TTS Sohee(환경 변수로 바꾸지 않았을 때)."""
    if voice.ENGINE == "qwen":
        assert voice.STYLE == "Sohee" and voice.REEL_STYLE == "Sohee-fast"
        assert {voice.STYLE, voice.REEL_STYLE} <= set(qwen.STYLES)
        assert voice.MODEL_DIR.name == "qwen3-tts"


def test_supertonic_reel_voice_needs_its_style_file(tmp_path):
    reel_style = voice.VOICES["supertonic"]["reel"][0]
    for name in voice.SUPERTONIC_FILES:  # 서비스 기본(F1)만 있다
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"")
    assert voice.model_files(reel_style, "supertonic")[-1] == f"voice_styles/{reel_style}.json"
    assert reel_style != voice.VOICES["supertonic"]["service"][0]
    assert voice.load_reel_voice(tmp_path, engine="supertonic") is None


def test_voice_passes_its_speed_to_engine():
    seen = []

    class Engine(_FakeEngine):
        def __call__(self, text, lang, style, steps, speed):
            seen.append((style, speed))
            return super().__call__(text, lang, style, steps, speed)

    voice.Voice(Engine(), "M", 1.2).seconds("빠르게")
    voice.Voice(Engine(), "F", ).seconds("기본")
    assert seen == [("M", 1.2), ("F", voice.SPEED)]


def test_real_voice_reads_mixed_text(tmp_path):
    pytest.importorskip("onnxruntime")
    if not all((voice.SUPERTONIC_DIR / name).is_file() for name in voice.SUPERTONIC_FILES):
        pytest.skip("음성 모델 파일이 없다(worker/scripts/fetch_tts.sh)")
    v = voice.load_voice(engine="supertonic")
    assert v is not None
    text = "CutPick으로 9:16 숏폼을 3분 만에"
    secs = v.seconds(text)
    assert 1 <= secs <= 8
    assert v.seconds(text) == secs
    out = v.synth(text, tmp_path / "a.wav")
    with wave.open(str(out)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        assert w.getnframes() / w.getframerate() == pytest.approx(secs, abs=0.05)
    assert voice.load_voice(engine="supertonic") is v


class _FakeEngine:
    sample_rate = 1000

    def __init__(self):
        self.calls = []

    def __call__(self, text, lang, style, steps, speed):
        import numpy as np

        self.calls.append(text)
        return np.zeros((1, 5000), dtype="float32"), [1.0]


class _PaddedEngine:
    """앞 0.5초·뒤 0.8초 무음(아주 작은 잡음) 사이에 1초 소리를 낸다. dur은 wav 전체 길이."""

    sample_rate = 1000

    def __init__(self, body=0.5):
        self.body = body
        self.calls = []

    def __call__(self, text, lang, style, steps, speed):
        import numpy as np

        self.calls.append(text)
        wav = np.concatenate([np.full(500, 1e-4), np.full(1000, self.body), np.full(800, 1e-4), np.zeros(200)])
        return wav.astype("float32")[None, :], [2.3]  # 끝 0.2초는 dur 밖이라 버려진다


def test_wav_trims_leading_and_trailing_silence_with_margins(tmp_path):
    engine = _PaddedEngine()
    v = voice.Voice(engine, None)
    expect = 1.0 + (voice.TRIM_LEAD_MS + voice.TRIM_TAIL_MS) / 1000
    assert v.seconds("안녕하세요") == pytest.approx(expect)
    cached = v._cache["안녕하세요"]
    assert len(cached) / engine.sample_rate == pytest.approx(expect)
    assert cached[: voice.TRIM_LEAD_MS].max() < 1e-3 and cached[voice.TRIM_LEAD_MS] == pytest.approx(0.5)
    out = v.synth("안녕하세요", tmp_path / "t.wav")
    with wave.open(str(out)) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(v.seconds("안녕하세요"))
    assert engine.calls == ["안녕하세요"]


def test_trim_keeps_pause_inside_sentence():
    import numpy as np

    wav = np.concatenate([np.zeros(300), np.full(400, 0.5), np.zeros(300), np.full(400, 0.5), np.zeros(300)])
    out = voice.trim_silence(wav.astype("float32"), 1000)
    assert len(out) == 400 + 300 + 400 + voice.TRIM_LEAD_MS + voice.TRIM_TAIL_MS


def test_trim_skips_short_noise_before_onset():
    import numpy as np

    # 말 앞 0.2초에 임계 바로 위 잡음 20ms(창 2개)가 있으면 그 뒤 이어진 소리부터 시작으로 본다
    noise = np.zeros(200)
    noise[50:70] = 0.5 * 10 ** (-39 / 20)
    wav = np.concatenate([noise, np.full(500, 0.5), np.zeros(200)]).astype("float32")
    out = voice.trim_silence(wav, 1000)
    assert len(out) == 500 + voice.TRIM_LEAD_MS + voice.TRIM_TAIL_MS


def test_trim_short_sound_uses_first_loud_window():
    import numpy as np

    wav = np.concatenate([np.zeros(300), np.full(30, 0.5), np.zeros(300)]).astype("float32")
    assert len(voice.trim_silence(wav, 1000)) == 30 + voice.TRIM_LEAD_MS + voice.TRIM_TAIL_MS


def test_all_silent_engine_output_is_short_silence(tmp_path):
    v = voice.Voice(_FakeEngine(), None)
    assert v.seconds("무음") == voice.SILENCE_SECONDS
    assert len(v._cache["무음"]) == round(_FakeEngine.sample_rate * voice.SILENCE_SECONDS)
    out = v.synth("무음", tmp_path / "z.wav")
    with wave.open(str(out)) as w:
        assert w.getnframes() / w.getframerate() == pytest.approx(voice.SILENCE_SECONDS)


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
    if not all((voice.SUPERTONIC_DIR / name).is_file() for name in voice.SUPERTONIC_FILES):
        pytest.skip("음성 모델 파일이 없다(worker/scripts/fetch_tts.sh)")
    v = voice.load_voice(engine="supertonic")
    for text in ("🆕 신메뉴 출시", "🀄 마작 클럽 오픈"):
        assert v.seconds(text) >= 0.5  # 앞뒤 무음을 잘라 "신메뉴 출시"가 약 0.85초
        out = v.synth(text, tmp_path / "e.wav")
        with wave.open(str(out)) as w:
            assert w.getnframes() / w.getframerate() == pytest.approx(v.seconds(text), abs=0.05)
    assert v.seconds("🆕") == voice.SILENCE_SECONDS
