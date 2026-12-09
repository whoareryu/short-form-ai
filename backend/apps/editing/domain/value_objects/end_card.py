"""마지막 안내 화면 값 객체. 채널 이름과 영상 링크는 사용자가 입력한 데이터다."""

import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

from apps.editing.domain.errors import InvalidValue

MAX_CHANNEL_NAME = 30
MAX_VIDEO_URL = 200


def _clean_channel(name: str | None) -> str | None:
    name = (name or "").strip()
    if not name:
        return None
    if len(name) > MAX_CHANNEL_NAME:
        raise InvalidValue(f"채널 이름은 {MAX_CHANNEL_NAME}자 이하여야 한다")
    # 이모지(So)·제어·서식 문자(ZWJ 등)는 렌더 글꼴에 없어 깨진다
    if any(unicodedata.category(c) in ("So", "Cc", "Cf", "Cs", "Co", "Cn") for c in name):
        raise InvalidValue("채널 이름에 이모지나 제어 문자를 쓸 수 없다")
    return name


def _clean_url(url: str | None) -> str | None:
    url = (url or "").strip()
    if not url:
        return None
    if len(url) > MAX_VIDEO_URL:
        raise InvalidValue(f"링크는 {MAX_VIDEO_URL}자 이하여야 한다")
    if not url.isascii() or any(c.isspace() or ord(c) < 32 or c in "\\<>\"'`" for c in url):
        raise InvalidValue("링크에 쓸 수 없는 문자가 있다")
    try:
        parts = urlsplit(url)
        parts.port  # 숫자가 아니거나 범위를 벗어난 포트는 ValueError
    except ValueError:  # "http://[" 같은 잘못된 주소
        raise InvalidValue("올바른 링크가 아니다") from None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise InvalidValue("링크는 http:// 또는 https://로 시작해야 한다")
    return url


@dataclass(frozen=True)
class EndCard:
    channel_name: str | None = None
    video_url: str | None = None

    @classmethod
    def of(cls, channel_name: str | None, video_url: str | None) -> "EndCard":
        """앞뒤 공백을 지우고 빈 문자열은 None으로 만든 뒤 검사한다."""
        return cls(_clean_channel(channel_name), _clean_url(video_url))

    def __post_init__(self) -> None:
        # 복원·직접 생성도 같은 검사를 거친다(이미 정리된 값은 그대로 통과)
        if (_clean_channel(self.channel_name), _clean_url(self.video_url)) != (self.channel_name, self.video_url):
            raise InvalidValue("정리되지 않은 안내 화면 값")
