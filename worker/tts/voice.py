"""사진 홍보 영상 AI 음성. 모델(Supertonic 3, 목소리 F1)이 없으면 load_voice가 None을 준다."""

import wave
from collections import OrderedDict
from pathlib import Path

import numpy as np

MODEL_DIR = Path(__file__).resolve().parent.parent / "assets" / "models" / "supertonic"
MODEL_FILES = (
    "onnx/duration_predictor.onnx",
    "onnx/text_encoder.onnx",
    "onnx/tts.json",
    "onnx/unicode_indexer.json",
    "onnx/vector_estimator.onnx",
    "onnx/vocoder.onnx",
    "voice_styles/F1.json",
)
LANG = "ko"
STEPS = 8
SPEED = 1.05
CACHE_SIZE = 64
SILENCE_SECONDS = 0.1  # 읽을 글자가 없는 문장(이모지뿐 등)이 내는 무음 길이. 0초 wav는 ffmpeg가 멈춘다

_loaded: dict[Path, "Voice"] = {}


def strip_unsupported(text: str) -> str:
    """엔진이 못 다루는 BMP 밖 문자(이모지 등)를 지우고 공백을 다듬는다."""
    return " ".join("".join(c for c in text if ord(c) <= 0xFFFF).split())


class Voice:
    def __init__(self, engine, style):
        self._engine = engine
        self._style = style
        self._cache: OrderedDict[str, np.ndarray] = OrderedDict()

    def _wav(self, text: str) -> np.ndarray:
        text = strip_unsupported(text)
        if not text:
            return np.zeros(round(self._engine.sample_rate * SILENCE_SECONDS), dtype="float32")
        if text in self._cache:
            self._cache.move_to_end(text)
        else:
            wav, dur = self._engine(text, LANG, self._style, STEPS, SPEED)
            self._cache[text] = wav[0, : int(self._engine.sample_rate * float(dur[0]))]
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return self._cache[text]

    def seconds(self, text: str) -> float:
        return len(self._wav(text)) / self._engine.sample_rate

    def synth(self, text: str, dest: Path) -> Path:
        pcm = (np.clip(self._wav(text), -1.0, 1.0) * 32767).astype("<i2")
        with wave.open(str(dest), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self._engine.sample_rate)
            w.writeframes(pcm.tobytes())
        return dest


def load_voice(model_dir: Path = MODEL_DIR) -> Voice | None:
    if not all((model_dir / name).is_file() for name in MODEL_FILES):
        return None
    key = model_dir.resolve()
    if key not in _loaded:
        from tts import supertonic  # onnxruntime은 모델이 있을 때만 읽는다

        engine = supertonic.load_text_to_speech(str(model_dir / "onnx"))
        style = supertonic.load_voice_style([str(model_dir / "voice_styles" / "F1.json")])
        _loaded[key] = Voice(engine, style)
    return _loaded[key]
