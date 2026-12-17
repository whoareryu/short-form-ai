"""faster-whisper(CTranslate2) 받아쓰기. 리눅스 GPU와 CPU 장비가 쓴다(docs/design/worker-linux-gpu.md 2장).

faster_whisper·ctranslate2는 함수 안에서만 import한다(패키지 없는 장비에서도 이 모듈은 import된다).
결과는 mlx_transcriber와 같은 SttSegment·Word 모양이고 같은 drop_non_speech를 거친다.
"""

from pathlib import Path

from stt.whisper import SttSegment, Transcriber, Word, dist_version, drop_non_speech

MODELS_DIR = Path(__file__).resolve().parent.parent / "assets" / "models" / "faster-whisper"
# CPU도 turbo int8: small int8보다 mlx와 일치 CER이 낮고(10.0% 대 18.2%) 시간은 1.8배뿐이다
# (docs/review-verification/worker-linux-gpu.md)
GPU_MODEL = CPU_MODEL = "large-v3-turbo"


def cuda_device_count() -> int:
    import ctranslate2

    return ctranslate2.get_cuda_device_count()


def _model_path(model: str) -> str:
    """scripts/fetch_whisper.sh로 받아 둔 폴더가 있으면 그 경로, 없으면 이름(faster-whisper가 HF 캐시에 받는다)."""
    local = MODELS_DIR / model
    return str(local) if local.is_dir() else model


def model_id(model: str) -> str:
    """분석 캐시 키의 모델 부분. 받아 둔 폴더면 파일마다 이름·크기·수정 시각(가중치 1.6GB를 매번 해시하지 않는다),
    아니면 이름(HF 캐시가 고른 판)이다."""
    path = Path(_model_path(model))
    if not path.is_dir():
        return model
    files = sorted(f for f in path.rglob("*") if f.is_file())
    stats = [f"{f.relative_to(path)}:{f.stat().st_size}:{f.stat().st_mtime_ns}" for f in files]
    return f"{model}[{','.join(stats)}]"


def _load(model: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel

    return WhisperModel(_model_path(model), device=device, compute_type=compute_type)


def faster_transcriber(model: str, device: str, compute_type: str, *, vad_filter: bool = True) -> Transcriber:
    """모델은 처음 부를 때 한 번 올리고 다시 쓴다. 올리기 실패(cuDNN 없음 등)는 그대로 예외로 올려 작업을 실패시킨다."""
    loaded = []

    def transcribe(wav: Path) -> list[SttSegment]:
        if not loaded:
            loaded.append(_load(model, device, compute_type))
        segments, _ = loaded[0].transcribe(
            str(wav), language="ko", word_timestamps=True, condition_on_previous_text=False, vad_filter=vad_filter)
        raw = [{"start": s.start, "end": s.end, "text": s.text, "words": s.words or [],
                "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob,
                "compression_ratio": s.compression_ratio} for s in segments]
        segs = []
        for i, s in enumerate(drop_non_speech(raw)):
            words = [Word(float(w.start), float(w.end), w.word.strip()) for w in s["words"]]
            segs.append(SttSegment(f"s{i}", float(s["start"]), float(s["end"]), s["text"].strip(), words))
        return segs

    # 분석 캐시 키에 들어가는 받아쓰기 버전(runner/analysis_cache.py)
    libs = f"faster-whisper={dist_version('faster-whisper')}:ctranslate2={dist_version('ctranslate2')}"
    transcribe.cache_id = f"faster:{model_id(model)}:{device}:{compute_type}:vad={vad_filter}:{libs}"
    return transcribe
