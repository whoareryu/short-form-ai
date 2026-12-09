"""문장 하나를 화면에 띄울 자막 조각(두 줄 이하)으로 나눈다.

고치지 않은 문장은 단어 시각을 쓰고, 고친 문장(words=None)은 문장 시간 범위를 글자 수 비율로 나눈다.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from stt.whisper import Word

_Token = tuple[str, float, float]  # (글자, 시작, 끝)


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str  # 줄은 "\n"으로 나눈다
    emphasis_words: list[str]


def chunk_sentence(text: str, start: float, end: float, words: list[Word] | None, *,
                   max_chars: int = 16, max_lines: int = 2, emphasis: Sequence[str] = ()) -> list[Cue]:
    if not text.strip():
        return []
    tokens = [(w.text.strip(), w.start, w.end) for w in words or [] if w.text.strip()]
    if not tokens:
        tokens = _by_chars(text.split(), start, end)
    tokens = [piece for t in tokens for piece in _split_long(t, max_chars)]

    groups: list[list[list[_Token]]] = []  # 조각 > 줄 > 낱말
    for tok in tokens:
        lines = groups[-1] if groups else None
        if lines and len(_line(lines[-1] + [tok])) <= max_chars:
            lines[-1].append(tok)
        elif lines and len(lines) < max_lines:
            lines.append([tok])
        else:
            groups.append([[tok]])

    cues = []
    for lines in groups:
        cue_text = "\n".join(_line(line) for line in lines)
        cues.append(Cue(lines[0][0][1], lines[-1][-1][2], cue_text, [w for w in emphasis if w in cue_text]))
    return cues


def _line(tokens: list[_Token]) -> str:
    return " ".join(t[0] for t in tokens)


def _by_chars(parts: list[str], start: float, end: float) -> list[_Token]:
    """낱말마다 글자 수(띄어쓰기 제외) 비율만큼 시간을 준다. 이어진 구간이 되도록 누적값으로 자른다."""
    total = sum(len(p) for p in parts)
    tokens, done = [], 0
    for p in parts:
        t0 = start + (end - start) * done / total
        done += len(p)
        tokens.append((p, t0, end if done == total else start + (end - start) * done / total))
    return tokens


def _split_long(tok: _Token, max_chars: int) -> list[_Token]:
    """한 줄보다 긴 낱말은 max_chars 글자씩 자르고 시간도 글자 비율로 나눈다."""
    text, start, end = tok
    if len(text) <= max_chars:
        return [tok]
    return _by_chars([text[i:i + max_chars] for i in range(0, len(text), max_chars)], start, end)
