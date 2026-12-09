"""받아쓰기. mlx-whisper는 맥 전용이라 mlx_transcriber 안에서만 import한다."""

import re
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

# 받아쓰기 모델이 무음·음악에서 문장 전체로 지어내는 문구(공백·문장 부호를 뺀 소문자).
# 앞의 셋은 worker/samples 무음 영상 두 개에서 실제로 나왔고, 뒤의 둘은 한국어 whisper에서 널리 알려진 것이다.
MADE_UP_PHRASES = frozenset({"다음영상에서만나요", "이시각세계였습니다", "한글자막by한효정",
                             "시청해주셔서감사합니다", "구독과좋아요부탁드립니다"})


def _normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).lower()


def drop_non_speech(raw: list[dict]) -> list[dict]:
    """whisper 자체 신뢰값으로 말이 아닌 구간(음악 등에서 지어낸 문장)을 버린다."""
    return [r for r in raw
            if not (r.get("no_speech_prob", 0.0) > 0.6 and r.get("avg_logprob", 0.0) < -1.0)
            and not r.get("avg_logprob", 0.0) < -2.0
            and not r.get("compression_ratio", 0.0) > 2.4]


def mlx_transcriber(model: str = DEFAULT_MODEL) -> Transcriber:
    def transcribe(wav: Path) -> list[SttSegment]:
        import mlx_whisper

        result = mlx_whisper.transcribe(
            str(wav), path_or_hf_repo=model, language="ko", word_timestamps=True,
            condition_on_previous_text=False)
        segs = []
        for i, s in enumerate(drop_non_speech(result["segments"])):
            words = [Word(float(w["start"]), float(w["end"]), w["word"].strip()) for w in s.get("words", [])]
            segs.append(SttSegment(f"s{i}", float(s["start"]), float(s["end"]), s["text"].strip(), words))
        return segs

    return transcribe


def drop_hallucinations(segs: list[SttSegment], silent: list[tuple[float, float]], *,
                        overlap: float = 0.8) -> list[SttSegment]:
    """빈 문장·길이 0 문장, 길이의 overlap 이상이 무음 구간과 겹치는 문장, 지어낸 문구뿐인 문장을 버린다."""
    kept = []
    for s in segs:
        length = s.end - s.start
        covered = sum(max(0.0, min(s.end, e) - max(s.start, b)) for b, e in silent)
        if not s.text.strip() or length <= 0 or _normalize(s.text) in MADE_UP_PHRASES:
            continue
        if covered / length >= overlap:
            continue
        kept.append(s)
    return kept
