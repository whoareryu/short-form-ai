"""사진 홍보 영상 AI 음성. 모델(Supertonic 3, 목소리 F1)이 없으면 load_voice가 None을 준다."""

import wave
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

_loaded: dict[Path, "Voice"] = {}


class Voice:
    def __init__(self, engine, style):
        self._engine = engine
        self._style = style
        self._cache: dict[str, np.ndarray] = {}

    def _wav(self, text: str) -> np.ndarray:
        if text not in self._cache:
            wav, dur = self._engine(text, LANG, self._style, STEPS, SPEED)
            self._cache[text] = wav[0, : int(self._engine.sample_rate * float(dur[0]))]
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
