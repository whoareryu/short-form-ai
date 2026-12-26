"""문장 하나를 화면에 띄울 자막 조각(두 줄 이하)으로 나눈다.

고치지 않은 문장은 단어 시각을 쓰고, 고친 문장(words=None)은 문장 시간 범위를 글자 수 비율로 나눈다.
조각마다 낱말 시각(word_times)도 같은 방식으로 남긴다(하이라이트 자막이 쓴다).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from stt.whisper import Word

_Token = tuple[str, float, float]  # (글자, 시작, 끝)
Fits = Callable[[str], bool]  # 한 줄 글자가 화면 한 줄에 들어가는가
Breaks = Callable[[str, str], bool]  # (앞 낱말, 뒤 낱말) 사이에서 줄·조각을 나누면 어색한가
MAX_EMPHASIS_WORDS = 10  # EDL emphasis_words 최대 개수
MIN_LAST_LETTERS = 4  # 마지막 조각 글자(띄어쓰기·문장부호 제외)가 이보다 적으면 앞 조각 끝 낱말을 넘겨받는다


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str  # 줄은 "\n"으로 나눈다
    emphasis_words: list[str]  # 조각 안 낱말의 앞부분과 같은 강조 낱말(여러 낱말 강조는 낱말별로 나눈다)
    word_times: list[tuple[float, float]]  # text.split() 낱말마다 (시작, 끝). 조각 시각 안으로 자른다


def chunk_sentence(text: str, start: float, end: float, words: list[Word] | None, *,
                   max_chars: int = 16, max_lines: int = 2, emphasis: Sequence[str] = (),
                   fits: Fits | None = None, breaks: Breaks | None = None) -> list[Cue]:
    """fits(줄 글자 -> 화면 폭 안인가)를 주면 한 줄은 max_chars 글자 안이면서 fits도 참이어야 한다.
    글자 수만으로는 한글처럼 넓은 글자가 화면에서 접히므로 plan은 렌더 글꼴로 잰 폭을 넘긴다.
    breaks를 주면 어색한 자리("쓸 수 / 있는")에서 나뉠 때 앞 줄 끝 낱말을 뒤 줄로 넘긴다(한도 안에서)."""
    if not text.strip():
        return []
    fit: Fits = (lambda s: len(s) <= max_chars and fits(s)) if fits else (lambda s: len(s) <= max_chars)  # noqa: E731
    clamp = lambda t: min(max(t, start), end)  # noqa: E731  단어 시각이 문장 범위를 넘어 옆 문장과 겹치지 않게
    tokens = [(w.text.strip(), clamp(w.start), clamp(w.end)) for w in words or [] if w.text.strip()]
    found = _arrange(_prepare(tokens, text, fit), start, end, fit, max_lines, breaks)
    if found is None:  # 단어 시각을 못 쓰면(글자가 빠졌거나 시각이 어긋남) 글자 수 비율로 나눈다
        found = _arrange(_prepare(_by_chars(text.split(), start, end), None, fit), start, end, fit, max_lines, breaks)
    groups, times = found or ([], [])

    parts = list(dict.fromkeys(p for phrase in emphasis for p in phrase.split()))
    cues = []
    for (cue_start, cue_end), lines in zip(times, groups, strict=True):
        cue_text = "\n".join(_line(line) for line in lines)
        marked = [p for p in parts if has_word(cue_text, p)][:MAX_EMPHASIS_WORDS]
        clip = lambda t: min(max(t, cue_start), cue_end)  # noqa: E731  조각 시각을 고친 만큼 낱말 시각도 안으로
        times = [(clip(t[1]), max(clip(t[1]), clip(t[2]))) for line in lines for t in line]
        cues.append(Cue(cue_start, cue_end, cue_text, marked, times))
    return cues


def _prepare(tokens: list[_Token], text: str | None, fit: Fits) -> list[_Token] | None:
    """단어 시각을 쓸 수 있으면 긴 낱말을 자른 토큰을, 아니면 None을 돌려준다."""
    if text is not None:
        same = "".join(t[0] for t in tokens).replace(" ", "") == "".join(text.split())
        ordered = all(a[1] <= b[1] and a[2] <= b[2] for a, b in zip(tokens, tokens[1:]))
        if not tokens or not same or not ordered:
            return None
    return [piece for t in tokens for piece in _split_long(t, fit)]


def _arrange(tokens: list[_Token] | None, start: float, end: float, fit: Fits, max_lines: int,
             breaks: Breaks | None = None):
    """토큰을 조각>줄로 묶고 조각 시각을 정한다. 시각이 겹치거나 길이 0이 남으면 None."""
    if tokens is None:
        return None
    groups: list[list[list[_Token]]] = []  # 조각 > 줄 > 낱말
    for tok in tokens:
        lines = groups[-1] if groups else None
        if lines and fit(_line(lines[-1] + [tok])):
            lines[-1].append(tok)
            continue
        head = _carry(lines[-1], tok, fit, breaks) if lines else [tok]
        if lines and len(lines) < max_lines:
            lines.append(head)
        else:
            groups.append([head])
    _rebalance_last(groups, fit, max_lines, breaks)
    times = [[lines[0][0][1], lines[-1][-1][2]] for lines in groups]
    for k, t in enumerate(times):
        if t[1] <= t[0]:  # 길이 0인 단어(whisper): 다음 조각 시작이나 문장 끝까지 늘려 글자가 사라지지 않게 한다
            t[1] = times[k + 1][0] if k + 1 < len(times) and times[k + 1][0] > t[0] else end
        if t[1] <= t[0]:
            t[0] = times[k - 1][1] if k else start
    prev = start
    for t in times:  # 조각끼리 겹치지 않고 시작이 줄어들지 않게
        t[0] = max(t[0], prev)
        if t[1] <= t[0]:
            return None
        prev = t[1]
    return groups, times


def _carry(line: list[_Token], tok: _Token, fit: Fits, breaks: Breaks | None) -> list[_Token]:
    """tok으로 새 줄을 열 때, 나뉘는 자리가 어색하면 앞 줄 끝 낱말을 새 줄로 넘긴다(앞 줄에 한 낱말은 남기고
    새 줄이 한도 안일 때만). 넘긴 낱말은 line에서 빠진다. 새 줄 첫 낱말 목록을 돌려준다."""
    head = [tok]
    while (breaks and len(line) > 1 and breaks(line[-1][0], head[0][0])
           and fit(_line([line[-1]] + head))):
        head.insert(0, line.pop())
    return head


def _rebalance_last(groups: list[list[list[_Token]]], fit: Fits, max_lines: int,
                    breaks: Breaks | None = None) -> None:
    """마지막 조각이 "합니다."처럼 짧게 남으면 앞 조각 끝 낱말을 넘겨 함께 띄운다(두 조각 모두 한도 안에서,
    breaks를 주면 넘긴 뒤 새로 생기는 경계가 어색하지 않을 때만)."""
    if len(groups) < 2:
        return
    prev = [t for line in groups[-2] for t in line]
    last = [t for line in groups[-1] for t in line]
    while (_letters(last) < MIN_LAST_LETTERS and len(prev) > 1
           and not (breaks and breaks(prev[-2][0], prev[-1][0]))
           and len(_wrap([prev[-1]] + last, fit)) <= max_lines):
        prev, last = prev[:-1], [prev[-1]] + last
    groups[-2:] = [_wrap(prev, fit), _wrap(last, fit)]


def _wrap(tokens: list[_Token], fit: Fits) -> list[list[_Token]]:
    lines: list[list[_Token]] = []
    for tok in tokens:
        if lines and fit(_line(lines[-1] + [tok])):
            lines[-1].append(tok)
        else:
            lines.append([tok])
    return lines


def _letters(tokens: list[_Token]) -> int:
    return sum(ch.isalnum() for t in tokens for ch in t[0])


def has_word(text: str, word: str) -> bool:
    """강조 단어의 각 낱말이 text의 어떤 낱말 앞부분과 같은가("사표"는 "사표를"에 있고 "표를"은 없다)."""
    tokens = text.split()
    return bool(word.split()) and all(any(t.startswith(p) for t in tokens) for p in word.split())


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


def _split_long(tok: _Token, fit: Fits) -> list[_Token]:
    """한 줄에 안 들어가는 낱말은 들어가는 만큼(적어도 한 글자)씩 앞에서부터 자르고 시간도 글자 비율로 나눈다."""
    text, start, end = tok
    if fit(text):
        return [tok]
    pieces = []
    while text:
        n = 1
        while n < len(text) and fit(text[:n + 1]):
            n += 1
        pieces.append(text[:n])
        text = text[n:]
    return _by_chars(pieces, start, end)
