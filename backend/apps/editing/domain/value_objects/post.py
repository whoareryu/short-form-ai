"""숏폼에 붙는 글(post) 값 객체. 작업자가 만들고 사용자가 고친다(영상은 다시 만들지 않는다).

해시태그는 `#` 없이 저장한다. 화면이 보여 줄 때 앞에 `#`을 붙인다. 공백·`#`·제어 문자(Cc)는 쓸 수 없다.
서식 문자(Cf)는 허용한다: 합성 이모지가 ZWJ(U+200D)로 이어진다."""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from apps.editing.domain.errors import InvalidValue

MAX_TITLE = 40
MAX_CAPTION = 300
MAX_HASHTAGS = 10
MAX_HASHTAG = 30
MAX_BODY = 3000
MAX_SECTIONS = 10
MAX_HEADING = 40
MAX_SECTION_TEXT = 1000


def _text(value: str, what: str, *, min_len: int, max_len: int) -> None:
    if "\x00" in value:
        raise InvalidValue(f"{what}에 NUL 문자를 쓸 수 없다")  # PostgreSQL jsonb에 저장할 수 없다
    if not min_len <= len(value) <= max_len or (min_len and not value.strip()):
        raise InvalidValue(f"{what}는 {min_len}~{max_len}자여야 한다")


def _hashtag(tag: str) -> None:
    _text(tag, "해시태그", min_len=1, max_len=MAX_HASHTAG)
    if any(c == "#" or c.isspace() or unicodedata.category(c) == "Cc" for c in tag):
        raise InvalidValue("해시태그는 # 없이 쓰고 공백·제어 문자를 넣을 수 없다")


@dataclass(frozen=True)
class PostSection:
    heading: str
    text: str

    def __post_init__(self) -> None:
        _text(self.heading, "소제목", min_len=1, max_len=MAX_HEADING)
        _text(self.text, "단락", min_len=1, max_len=MAX_SECTION_TEXT)


@dataclass(frozen=True)
class Post:
    """title·caption은 늘 있고, body·sections는 긴 글(일기)에만 있다. 목록은 튜플로 둔다."""

    title: str
    caption: str
    hashtags: Sequence[str] = ()
    body: str | None = None
    sections: Sequence[PostSection] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hashtags", tuple(self.hashtags))
        if self.sections is not None:
            object.__setattr__(self, "sections", tuple(self.sections))
        _text(self.title, "제목", min_len=1, max_len=MAX_TITLE)
        _text(self.caption, "캡션", min_len=1, max_len=MAX_CAPTION)
        if len(self.hashtags) > MAX_HASHTAGS:
            raise InvalidValue(f"해시태그는 {MAX_HASHTAGS}개 이하여야 한다")
        for tag in self.hashtags:
            _hashtag(tag)
        if self.body is not None:
            _text(self.body, "본문", min_len=1, max_len=MAX_BODY)
        if self.sections is not None and not 1 <= len(self.sections) <= MAX_SECTIONS:
            raise InvalidValue(f"단락은 1~{MAX_SECTIONS}개여야 한다")
