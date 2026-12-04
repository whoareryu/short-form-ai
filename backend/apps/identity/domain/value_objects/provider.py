"""로그인 제공자."""

from enum import StrEnum


class Provider(StrEnum):
    GOOGLE = "google"
    KAKAO = "kakao"
