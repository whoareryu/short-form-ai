"""숏폼 평가 값."""

from enum import StrEnum

NOTE_MAX_LENGTH = 300  # 선택 메모, 앞뒤 공백을 뗀 글자 수


class FeedbackRating(StrEnum):
    GOOD = "good"  # 좋아요
    BAD = "bad"  # 아쉬워요


class FeedbackReason(StrEnum):
    """아쉬워요의 이유. 여러 개 고를 수 있다."""

    BAD_CUT = "bad_cut"  # 구간이 어색함
    BAD_SUBTITLE = "bad_subtitle"  # 자막이 틀림
    BAD_BLUR = "bad_blur"  # 블러가 잘못됨
    BAD_FRAMING = "bad_framing"  # 화면 구도
    BORING = "boring"  # 재미없음
    OTHER = "other"
