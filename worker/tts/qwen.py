"""Qwen3-TTS 1.7B CustomVoice(Apache-2.0) 엔진. torch가 든 전용 venv(worker/tts/qwen3/.venv)의 합성 서버
(`qwen3/server.py`)를 하위 프로세스로 띄워 모델을 한 번 올리고 문장마다 재사용한다. 서버는 IDLE초 동안 요청이
없으면 스스로 끝나 GPU 메모리를 돌려주고, 다음 요청 때 다시 띄운다.

Supertonic 엔진과 같은 호출 모양(engine(text, lang, style, steps, speed) → (wav[1, N], [초]), sample_rate)이라
voice.Voice가 그대로 쓴다. 잡음 시드는 np.random에서 뽑으므로 np.random.seed를 고정하면(설명 릴스 SeededVoice)
같은 문장은 같은 소리가 된다. speed가 1이 아니면 FFmpeg atempo(음높이 유지)로 빠르게 한다."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent / "qwen3"
PYTHON = HERE / ".venv" / "bin" / "python"
SERVER = HERE / "server.py"
MODEL_DIR = Path(__file__).resolve().parent.parent / "assets" / "models" / "qwen3-tts"
MODEL_FILES = (
    "config.json",
    "generation_config.json",
    "merges.txt",
    "model.safetensors",
    "preprocessor_config.json",
    "speech_tokenizer/config.json",
    "speech_tokenizer/configuration.json",
    "speech_tokenizer/model.safetensors",
    "speech_tokenizer/preprocessor_config.json",
    "tokenizer_config.json",
    "vocab.json",
)
LANGUAGE = "Korean"
IDLE = 20.0  # 이만큼 쉬면 서버가 끝난다. 한 편 안의 문장은 이어서 부르고, 잠금을 놓은 뒤 다음 GPU 작업(FLUX 등)과 메모리를 겹치지 않게 짧게
LANGS = {"ko": "Korean"}
# 목소리 이름 → (화자, 말투 지시). 릴스는 같은 Sohee에 빠르게 말하라는 지시를 붙여 atempo를 덜 쓴다
# (2026-12-19 측정: 같은 시드 세 문장 11.7초 → 8.9초. 한국어 지시 "빠른 속도로…"는 11.1초로 거의 그대로)
STYLES = {
    "Sohee": {"speaker": "Sohee"},
    "Sohee-fast": {"speaker": "Sohee", "instruct": "Speak quickly and energetically, like a short-form video narrator."},
}
SAMPLING = ("temperature", "top_k", "top_p", "subtalker_temperature")  # STYLES에 적으면 서버가 생성에 넘긴다


class QwenError(RuntimeError):
    pass


def ready(model_dir: Path = MODEL_DIR, python: Path | None = None) -> bool:
    python = python or PYTHON
    return python.is_file() and all((model_dir / n).is_file() for n in MODEL_FILES)


def atempo(wav: np.ndarray, sample_rate: int, speed: float, run=subprocess.run) -> np.ndarray:
    """음높이를 지키며 speed배 빠르게(FFmpeg atempo, 0.5~2.0)."""
    if abs(speed - 1.0) < 1e-6 or not len(wav):
        return wav
    out = run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0",
               "-af", f"atempo={speed:g}", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1", "pipe:1"],
              input=np.ascontiguousarray(wav, dtype="<f4").tobytes(), capture_output=True, check=True)
    return np.frombuffer(out.stdout, dtype="<f4").copy()


class QwenEngine:
    def __init__(self, model_dir: Path = MODEL_DIR, python: Path = PYTHON, idle: float = IDLE, popen=subprocess.Popen):
        self.model_dir, self.python, self.idle, self._popen = Path(model_dir), Path(python), idle, popen
        self._proc = None
        self.sample_rate = 24000  # 서버가 준비되면 그 값으로 바꾼다

    def _server(self):
        if self._proc is None or self._proc.poll() is not None:
            env = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}  # 작업자 venv의 CUDA 라이브러리가 torch 것을 가리지 않게
            self._proc = self._popen([str(self.python), str(SERVER), str(self.model_dir), "--idle", str(self.idle)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
            msg = self._read()
            if not msg.get("ready"):
                raise QwenError(f"음성 서버가 준비되지 않았다: {msg}")
            self.sample_rate = int(msg["sample_rate"])
        return self._proc

    def _read(self) -> dict:
        line = self._proc.stdout.readline()
        if not line:
            code = self._proc.wait()
            raise QwenError(f"음성 서버가 끝났다(종료 코드 {code})")
        return json.loads(line)

    def _ask(self, req: dict) -> dict:
        for attempt in (0, 1):  # 쉬다 끝난 서버에 보냈으면 한 번 다시 띄운다
            proc = self._server()
            try:
                proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
                proc.stdin.flush()
                return self._read()
            except (BrokenPipeError, QwenError):
                if attempt:
                    raise
                self._proc = None
        raise AssertionError("도달하지 않는다")

    def __call__(self, text: str, lang: str, style: str, steps: int, speed: float):
        seed = int(np.random.randint(0, 2**31 - 1))
        spec = STYLES.get(style, {"speaker": style})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "say.npy"
            msg = self._ask({"text": text, "speaker": spec["speaker"], "instruct": spec.get("instruct"),
                             "language": LANGS.get(lang, lang), "seed": seed, "out": str(out),
                             **{k: spec[k] for k in SAMPLING if k in spec}})
            if not msg.get("ok"):
                raise QwenError(f"합성 실패: {msg.get('error')}")
            wav = np.load(out)
        self.sample_rate = int(msg["sample_rate"])
        wav = atempo(wav, self.sample_rate, speed)
        return wav[None, :], np.array([len(wav) / self.sample_rate])

    def close(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.stdin.close()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
