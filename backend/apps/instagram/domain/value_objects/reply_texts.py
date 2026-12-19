"""키워드와 안내 문구(apps/instagram/replies.json). 메타는 메시지 텍스트를 UTF-8 1000바이트 이하로 받는다."""

from dataclasses import dataclass

MAX_TEXT_BYTES = 1000


def _normalize(text: str) -> str:
    """공백을 모두 빼고 대소문자를 무시한다."""
    return "".join(text.split()).casefold()


@dataclass(frozen=True)
class ReplyTexts:
    keywords: tuple[str, ...]
    keyword_reply: str
    default_dm_reply: str

    def __post_init__(self) -> None:
        if not any(_normalize(k) for k in self.keywords):
            raise ValueError("키워드가 하나는 있어야 한다")
        for text in (self.keyword_reply, self.default_dm_reply):
            if not text.strip() or len(text.encode()) > MAX_TEXT_BYTES:
                raise ValueError(f"안내 문구는 비어 있지 않고 UTF-8 {MAX_TEXT_BYTES}바이트 이하여야 한다")

    def matches(self, text: str) -> bool:
        body = _normalize(text)
        return any(k and k in body for k in map(_normalize, self.keywords))
