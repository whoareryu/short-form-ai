"""키워드별 안내 문구(apps/instagram/replies.json). 메타는 메시지 텍스트를 UTF-8 1000바이트 이하로 받는다."""

from dataclasses import dataclass

MAX_TEXT_BYTES = 1000


def _normalize(text: str) -> str:
    """공백을 모두 빼고 대소문자를 무시한다."""
    return "".join(text.split()).casefold()


def _check_text(text: str) -> None:
    if not text.strip() or len(text.encode()) > MAX_TEXT_BYTES:
        raise ValueError(f"안내 문구는 비어 있지 않고 UTF-8 {MAX_TEXT_BYTES}바이트 이하여야 한다")


@dataclass(frozen=True)
class KeywordReply:
    keywords: tuple[str, ...]
    reply: str

    def __post_init__(self) -> None:
        if not any(_normalize(k) for k in self.keywords):
            raise ValueError("키워드가 하나는 있어야 한다")
        _check_text(self.reply)

    def matches(self, body: str) -> bool:
        return any(k and k in body for k in map(_normalize, self.keywords))


@dataclass(frozen=True)
class ReplyTexts:
    keyword_replies: tuple[KeywordReply, ...]
    default_dm_reply: str

    def __post_init__(self) -> None:
        if not self.keyword_replies:
            raise ValueError("키워드 문구가 하나는 있어야 한다")
        _check_text(self.default_dm_reply)

    def reply_for(self, text: str) -> str | None:
        """키워드가 여럿 들어 있으면 replies.json 순서상 먼저 나오는 항목의 문구를 쓴다."""
        body = _normalize(text)
        return next((kr.reply for kr in self.keyword_replies if kr.matches(body)), None)
