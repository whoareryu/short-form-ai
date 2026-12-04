"""닉네임 값 객체. 서비스 안에서 쓰는 이름이다."""

import re
from dataclasses import dataclass

from apps.identity.domain.errors import InvalidNickname

_PATTERN = re.compile(r"[가-힣A-Za-z0-9_]{2,12}")


@dataclass(frozen=True)
class Nickname:
    value: str

    def __post_init__(self) -> None:
        if not _PATTERN.fullmatch(self.value):
            raise InvalidNickname("닉네임은 2~12자의 한글·영문·숫자·_만 쓸 수 있다")

    @property
    def key(self) -> str:
        """중복 검사용. 대소문자를 구분하지 않는다."""
        return self.value.casefold()
