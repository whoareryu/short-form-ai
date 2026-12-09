"""받아쓰기. mlx-whisper는 맥 전용이라 mlx_transcriber 안에서만 import한다."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODEL = "mlx-community/whisper-large-v3-turbo"


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class SttSegment:
    segment_id: str
    start: float
    end: float
    text: str
    words: list[Word]


Transcriber = Callable[[Path], list[SttSegment]]


def mlx_transcriber(model: str = DEFAULT_MODEL) -> Transcriber:
    def transcribe(wav: Path) -> list[SttSegment]:
        import mlx_whisper

        result = mlx_whisper.transcribe(
            str(wav), path_or_hf_repo=model, language="ko", word_timestamps=True,
            condition_on_previous_text=False)
        segs = []
        for i, s in enumerate(result["segments"]):
            words = [Word(float(w["start"]), float(w["end"]), w["word"].strip()) for w in s.get("words", [])]
            segs.append(SttSegment(f"s{i}", float(s["start"]), float(s["end"]), s["text"].strip(), words))
        return segs

    return transcribe


def drop_hallucinations(segs: list[SttSegment], silent: list[tuple[float, float]], *,
                        overlap: float = 0.8) -> list[SttSegment]:
    """길이의 overlap 이상이 무음 구간과 겹치는 문장을 버린다(조용한 구간에서 지어낸 문장)."""
    kept = []
    for s in segs:
        length = s.end - s.start
        covered = sum(max(0.0, min(s.end, e) - max(s.start, b)) for b, e in silent)
        if length > 0 and covered / length >= overlap:
            continue
        kept.append(s)
    return kept
