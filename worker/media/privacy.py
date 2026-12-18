"""좌표가 새지 않는지 기계로 본다(여행일지). LLM 입력과 complete 결과, 올리는 meta.json에 쓴다.

좌표를 소수점 2~6자리로 반올림·버림한 문자열이 JSON으로 만든 값 안에 있으면 PrivacyError다. 오류 문구에 좌표를
넣지 않는다(작업 실패 사유와 로그로 나간다).

경계(오탐을 줄이는 근거):
- 앞에 숫자가 붙으면 다른 수다("135.16"은 35.16이 아니다).
- 소수 2~3자리 꼴(약 1km~100m)은 뒤에도 숫자가 없어야 한다("35.1599"는 35.159가 아니라 다른 점이다). 소수 4자리
  이상(약 10m 이하)은 뒤에 숫자가 더 붙어도 그 정밀도로 위치가 새므로 잡는다.
- 숫자가 모두 4개 미만인 꼴("2.75", "3.5")은 보지 않는다. 구성표 seconds 같은 짧은 수와 겹쳐 잘못 걸리고, 적도·본초
  자오선 근처가 아니면 좌표에서 나오지 않는다. 그런 좌표도 소수 3자리 이상 꼴("2.751")은 잡는다.
"""

import json
import math
import re
import subprocess
from collections.abc import Iterable
from typing import Any

from llm.claude_cli import Runner

DIGITS = range(2, 7)
MIN_SIGNIFICANT = 4  # 꼴의 숫자 개수 하한
OPEN_TAIL = 4  # 이 자릿수 이상 꼴은 뒤에 숫자가 이어져도 잡는다


class PrivacyError(RuntimeError):
    """좌표가 LLM 입력이나 결과에 들어갔다. 다시 해도 같으니 재시도하지 않는 실패다."""


def _forms(value: float) -> set[tuple[str, int]]:
    out = set()
    for d in DIGITS:
        for v in (value, abs(value)):
            for text in (f"{v:.{d}f}", f"{math.trunc(v * 10 ** d) / 10 ** d:.{d}f}"):
                if sum(c.isdigit() for c in text) >= MIN_SIGNIFICANT:
                    out.add((text, d))
    return out


def coord_patterns(coords: Iterable[tuple[float, float]]) -> re.Pattern | None:
    forms = {f for lat, lon in coords for v in (lat, lon) for f in _forms(v)}
    if not forms:
        return None
    parts = [rf"(?<!\d){re.escape(text)}" + ("" if d >= OPEN_TAIL else r"(?!\d)")
             for text, d in sorted(forms, key=lambda f: len(f[0]), reverse=True)]
    return re.compile("|".join(parts))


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
