"""AI 음성(사진 홍보 영상, 우리 계정 릴스, 설명 릴스). 엔진·모델이 없으면 load_voice가 None을 준다.

엔진은 ENGINE 한 곳에서 고른다(환경 변수 CUTPICK_TTS_ENGINE으로 바꿀 수 있다): qwen(Qwen3-TTS 1.7B CustomVoice의
한국어 여성 화자 Sohee, 사용자 결정 2026-12-19, tts/qwen.py) 또는 supertonic(Supertonic 3 ONNX, 예전 기본).
서비스(사용자 사진 홍보 영상)는 기본값(STYLE, SPEED)을 쓰고, 우리 계정 릴스(devlog·studio)는 REEL_STYLE·REEL_SPEED를 쓴다."""

import os
import wave
from collections import OrderedDict
from pathlib import Path

import numpy as np

SUPERTONIC_DIR = Path(__file__).resolve().parent.parent / "assets" / "models" / "supertonic"
SUPERTONIC_FILES = (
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
# 엔진별 (서비스 목소리, 속도), (릴스 목소리, 속도). Supertonic 릴스는 나긋한 F1 대신 또렷한 M1
# (후보 비교 docs/design/devlog-promo-reels.md 5장). Qwen은 화자 Sohee 하나, 릴스는 빠르게 말하라는 지시를 붙인
# Sohee-fast(tts/qwen.py STYLES)이고 나머지 속도는 FFmpeg atempo로 맞춘다
VOICES = {
    "supertonic": {"service": ("F1", 1.05), "reel": ("M1", 1.2)},
    "qwen": {"service": ("Sohee", 1.1), "reel": ("Sohee-fast", 1.25)},
}
ENGINES = {"supertonic": "Supertonic 3 (onnx, 로컬)", "qwen": "Qwen3-TTS 1.7B CustomVoice (로컬)"}
ENGINE = os.environ.get("CUTPICK_TTS_ENGINE") or "qwen"
if ENGINE not in VOICES:
    raise ValueError(f"CUTPICK_TTS_ENGINE은 {sorted(VOICES)} 중 하나: {ENGINE}")
STYLE, SPEED = VOICES[ENGINE]["service"]
REEL_STYLE, REEL_SPEED = VOICES[ENGINE]["reel"]
CACHE_SIZE = 64
SILENCE_SECONDS = 0.1  # 읽을 글자가 없는 문장(이모지뿐 등)이 내는 무음 길이. 0초 wav는 ffmpeg가 멈춘다
# 합성 wav 앞뒤 무음 잘라내기(docs/design/promo-curiosity.md 4.0). 10ms 창 RMS가 문장 최대 대비 TRIM_DB 아래면 무음
TRIM_DB = -40
TRIM_LEAD_MS = 30  # 소리 시작 앞에 남기는 여유(약하게 시작하는 무성 자음)
TRIM_TAIL_MS = 50  # 소리 끝 뒤에 남기는 여유(받침·숨 꼬리)
TRIM_WINDOW_MS = 10
TRIM_ONSET_WINDOWS = 5  # 앞쪽은 이만큼 연속 창이 임계 이상인 곳을 말 시작으로 본다(임계 언저리 합성기 잡음 건너뛰기)

_engines: dict[tuple[str, Path], object] = {}
_loaded: dict[tuple[str, Path, str, float], "Voice"] = {}


def strip_unsupported(text: str) -> str:
    """엔진이 못 다루는 BMP 밖 문자(이모지 등)를 지우고 공백을 다듬는다."""
    return " ".join("".join(c for c in text if ord(c) <= 0xFFFF).split())


def trim_silence(wav: np.ndarray, sample_rate: int) -> np.ndarray | None:
    """앞뒤 무음만 잘라낸다(문장 안 쉼은 둔다). 전부 무음이면 None."""
    win = max(1, round(sample_rate * TRIM_WINDOW_MS / 1000))
    padded = np.pad(wav, (0, -len(wav) % win))
    rms = np.sqrt(np.mean(np.square(padded.reshape(-1, win), dtype="float64"), axis=1))
    peak = rms.max() if len(rms) else 0.0
    if peak <= 0:
        return None
    mask = rms >= peak * 10 ** (TRIM_DB / 20)
    loud = np.flatnonzero(mask)
    onset = np.flatnonzero(np.convolve(mask, np.ones(TRIM_ONSET_WINDOWS), "valid") == TRIM_ONSET_WINDOWS)
    first = onset[0] if len(onset) else loud[0]  # 이어진 소리가 짧으면 첫 큰 창
    start = max(0, first * win - round(sample_rate * TRIM_LEAD_MS / 1000))
    end = min(len(wav), (loud[-1] + 1) * win + round(sample_rate * TRIM_TAIL_MS / 1000))
    return wav[start:end]


class Voice:
    def __init__(self, engine, style, speed: float = SPEED):
        self._engine = engine
        self._style = style
        self._speed = speed
        self._cache: OrderedDict[str, np.ndarray] = OrderedDict()

    def _silence(self) -> np.ndarray:
        return np.zeros(round(self._engine.sample_rate * SILENCE_SECONDS), dtype="float32")

    def _wav(self, text: str) -> np.ndarray:
        """앞뒤 무음을 잘라낸 소리. seconds와 synth가 같은 값을 쓴다."""
        text = strip_unsupported(text)
        if not text:
            return self._silence()
        if text in self._cache:
            self._cache.move_to_end(text)
        else:
            sr = self._engine.sample_rate
            wav, dur = self._engine(text, LANG, self._style, STEPS, self._speed)
            trimmed = trim_silence(wav[0, : int(sr * float(dur[0]))], sr)
            self._cache[text] = self._silence() if trimmed is None else trimmed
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


def _qwen():
    from tts import qwen

    return qwen


def default_dir(engine: str | None = None) -> Path:
    return _qwen().MODEL_DIR if (engine or ENGINE) == "qwen" else SUPERTONIC_DIR


MODEL_DIR = default_dir()


def model_files(style: str = STYLE, engine: str | None = None) -> tuple[str, ...]:
    """그 목소리로 말하는 데 필요한 모델 파일. Supertonic은 목소리 파일만 바뀌고 Qwen은 화자가 모델 안에 있다."""
    if (engine or ENGINE) == "qwen":
        return _qwen().MODEL_FILES
    return tuple(n for n in SUPERTONIC_FILES if not n.startswith("voice_styles/")) + (f"voice_styles/{style}.json",)


def load_voice(model_dir: Path | None = None, style: str | None = None, speed: float | None = None,
               engine: str | None = None) -> Voice | None:
    """엔진(기본 ENGINE)의 목소리. 모델 파일(Qwen은 전용 venv까지)이 없으면 None. 엔진은 한 번만 올려 재사용한다."""
    engine = engine or ENGINE
    model_dir = Path(model_dir or default_dir(engine))
    service = VOICES[engine]["service"]
    style, speed = style or service[0], service[1] if speed is None else speed
    if not all((model_dir / name).is_file() for name in model_files(style, engine)):
        return None
    if engine == "qwen" and not _qwen().ready(model_dir):
        return None
    key = (engine, model_dir.resolve(), style, speed)
    if key not in _loaded:
        if key[:2] not in _engines:
            if engine == "qwen":
                _engines[key[:2]] = _qwen().QwenEngine(model_dir)  # 서버는 첫 문장 때 띄운다
            else:
                from tts import supertonic  # onnxruntime은 모델이 있을 때만 읽는다

                _engines[key[:2]] = supertonic.load_text_to_speech(str(model_dir / "onnx"))
        if engine == "qwen":
            voice_style = style
        else:
            from tts import supertonic

            voice_style = supertonic.load_voice_style([str(model_dir / "voice_styles" / f"{style}.json")])
        _loaded[key] = Voice(_engines[key[:2]], voice_style, speed)
    return _loaded[key]


def load_reel_voice(model_dir: Path | None = None, engine: str | None = None) -> Voice | None:
    """우리 계정 릴스(devlog·studio)·설명 릴스용 목소리. 모델이 없으면 None."""
    engine = engine or ENGINE
    style, speed = VOICES[engine]["reel"]
    return load_voice(model_dir, style, speed, engine)
