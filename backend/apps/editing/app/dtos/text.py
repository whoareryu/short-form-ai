"""외부에서 들어오는 문자열의 공통 제약."""

from typing import Annotated

from pydantic import AfterValidator


def _reject_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL 문자는 허용되지 않는다")  # PostgreSQL text·jsonb에 저장할 수 없다
    return value


Text = Annotated[str, AfterValidator(_reject_nul)]
