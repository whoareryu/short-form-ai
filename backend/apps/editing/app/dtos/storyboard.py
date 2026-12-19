"""사진 홍보 영상의 장면 구성표. 원본 계약은 `docs/spec/job-results.schema.json`의 `storyboard`다."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from apps.editing.app.dtos.edl import STRICT
from apps.editing.app.dtos.text import Text
from apps.editing.domain.errors import InvalidValue

HOOK_SECONDS = 1.5
END_CARD_SECONDS = 2.5  # end_card.seconds를 생략했을 때의 기본값
MIN_TOTAL_SECONDS = 15
MAX_TOTAL_SECONDS = 30
TRAVEL_MAX_TOTAL_SECONDS = 60  # 여행일지 영상 상한(장면은 3~20개)
DIARY_SCENE_SECONDS = (1.5, 8)  # 여행일지 영상·브이로그 장면 하나의 길이(최소, 최대)
Motion = Literal["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "static"]
Music = Literal["calm", "bright", "upbeat"]


class Scene(BaseModel):
    model_config = STRICT
    photo: Annotated[int, Field(ge=1, strict=True)]  # 1부터, 사진 수 이하는 validate_storyboard가 본다
    motion: Motion
    caption: Annotated[Text, Field(max_length=60)]
    caption_at: Literal["top", "bottom"]
    seconds: Annotated[float, Field(ge=2, le=8, strict=True)]


class EndCardText(BaseModel):
    model_config = STRICT
    title: Annotated[Text, Field(min_length=1, max_length=20)]
    cta: Annotated[Text, Field(max_length=25)]
    seconds: Annotated[float, Field(ge=2.5, le=5, strict=True)] = END_CARD_SECONDS


class Storyboard(BaseModel):
    model_config = STRICT
    hook_title: Annotated[Text, Field(min_length=1, max_length=40)]
    scenes: Annotated[list[Scene], Field(min_length=3, max_length=8)]
    end_card: EndCardText
    music: Music

    def duration(self) -> float:
        """훅 + 장면 + 끝 카드를 더한 영상 길이(초)."""
        return sum(s.seconds for s in self.scenes) + HOOK_SECONDS + self.end_card.seconds


class TravelStoryboard(Storyboard):
    """여행일지 구성표. 키와 장면 규칙은 같고 장면 수만 3~20개다(길이 15~60초는 validate_storyboard가 본다)."""

    scenes: Annotated[list[Scene], Field(min_length=3, max_length=20)]


class DiaryScene(BaseModel):
    """여행일지 영상·브이로그 장면. item은 입력의 촬영 시각순 번호(1..N, diary/meta.json의 정렬 순서)다.
    올린 순서(inputs/{n}의 n)와 다르다. start~end는 그 입력 안의 구간(초)이다.
    sound는 원래 소리를 켤지(original), 음악만 둘지(music). motion은 사진 장면만 쓰고 클립은 null이다."""

    model_config = STRICT
    item: Annotated[int, Field(ge=1, strict=True)]  # 촬영 시각순 번호(올린 순서가 아니다)
    start: Annotated[float, Field(ge=0, strict=True)]
    end: Annotated[float, Field(ge=0, strict=True)]
    caption: Annotated[Text, Field(max_length=60)]
    caption_at: Literal["top", "bottom"]
    sound: Literal["original", "music"]
    motion: Motion | None = None


class DiaryStoryboard(BaseModel):
    """여행일지 영상·브이로그 구성표. 훅 제목은 첫 장면 위에 띄워 길이에 더하지 않는다."""

    model_config = STRICT
    hook_title: Annotated[Text, Field(min_length=1, max_length=40)]
    scenes: Annotated[list[DiaryScene], Field(min_length=3, max_length=20)]
    end_card: EndCardText
    music: Music

    def duration(self) -> float:
        """장면 + 끝 카드를 더한 영상 길이(초)."""
        return sum(s.end - s.start for s in self.scenes) + self.end_card.seconds


def validate_diary_storyboard(sb: DiaryStoryboard, item_count: int) -> None:
    """촬영 시각순 번호(입력 수 이하, 장면 순서대로 줄지 않음), 장면 길이, 전체 길이 규칙. 어기면 InvalidValue."""
    items = [s.item for s in sb.scenes]
    if max(items) > item_count:
        raise InvalidValue(f"없는 입력 번호가 있다(입력 {item_count}개)")
    if items != sorted(items):
        raise InvalidValue("장면은 입력 순서대로여야 한다")
    low, high = DIARY_SCENE_SECONDS
    if any(not low <= s.end - s.start <= high for s in sb.scenes):
        raise InvalidValue(f"장면 하나는 {low}~{high}초여야 한다")
    total = sb.duration()
    if not MIN_TOTAL_SECONDS <= total <= TRAVEL_MAX_TOTAL_SECONDS:
        raise InvalidValue(f"영상 길이는 {MIN_TOTAL_SECONDS}~{TRAVEL_MAX_TOTAL_SECONDS}초여야 한다(지금 {total}초)")


def validate_storyboard(sb: Storyboard, photo_count: int, max_total_seconds: float = MAX_TOTAL_SECONDS) -> None:
    """사진 번호와 전체 길이 규칙. 어기면 InvalidValue."""
    used = {s.photo for s in sb.scenes}
    if max(used) > photo_count:
        raise InvalidValue(f"없는 사진 번호가 있다(사진 {photo_count}장)")
    if len(used) < photo_count:
        raise InvalidValue("모든 사진이 한 번 이상 나와야 한다")
    total = sb.duration()
    if not MIN_TOTAL_SECONDS <= total <= max_total_seconds:
        raise InvalidValue(f"영상 길이는 {MIN_TOTAL_SECONDS}~{max_total_seconds}초여야 한다(지금 {total}초)")
