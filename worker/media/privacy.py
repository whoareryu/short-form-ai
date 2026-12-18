"""좌표가 새지 않는지 기계로 본다(여행일지). LLM 입력과 complete 결과, 올리는 meta.json에 쓴다.

좌표를 소수점 2~6자리로 반올림·버림한 문자열이 JSON으로 만든 값 안에 있으면 PrivacyError다. 앞에 숫자가 붙은
것("137.56")은 다른 수로 본다. 오류 문구에 좌표를 넣지 않는다(작업 실패 사유와 로그로 나간다).
"""

import json
import math
import re
import subprocess
from collections.abc import Iterable
from typing import Any

from llm.claude_cli import Runner

DIGITS = range(2, 7)


class PrivacyError(RuntimeError):
    """좌표가 LLM 입력이나 결과에 들어갔다. 다시 해도 같으니 재시도하지 않는 실패다."""


def _forms(value: float) -> set[str]:
    out = set()
    for d in DIGITS:
        for v in (value, abs(value)):
            out.add(f"{v:.{d}f}")
            out.add(f"{math.trunc(v * 10 ** d) / 10 ** d:.{d}f}")
    return out


def coord_patterns(coords: Iterable[tuple[float, float]]) -> re.Pattern | None:
    forms = {f for lat, lon in coords for v in (lat, lon) for f in _forms(v)}
    if not forms:
        return None
    return re.compile("|".join(rf"(?<![\d]){re.escape(f)}" for f in sorted(forms, key=len, reverse=True)))


def assert_no_coords(obj: Any, coords: Iterable[tuple[float, float]]) -> None:
    """obj(문자열이면 그대로, 아니면 JSON)에 좌표 꼴 문자열이 있으면 PrivacyError."""
    pattern = coord_patterns(coords)
    if pattern is None:
        return
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    if pattern.search(text):
        raise PrivacyError("좌표로 보이는 값이 LLM 입력이나 결과에 들어가 작업을 멈춘다")


def guard_runner(run: Runner, coords: list[tuple[float, float]]) -> Runner:
    """claude -p를 부르기 전 명령(시스템 프롬프트)과 stdin 입력을 assert_no_coords로 본다."""
    def guarded(command, **kwargs) -> subprocess.CompletedProcess:
        assert_no_coords(" ".join(command), coords)
        assert_no_coords(kwargs.get("input") or "", coords)
        return run(command, **kwargs)
    return guarded
