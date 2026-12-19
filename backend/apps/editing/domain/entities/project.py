"""Project Aggregate 루트."""

import re
from collections.abc import Mapping, Sequence
from typing import Any
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from apps.editing.domain.errors import (
    InvalidStateTransition,
    InvalidUpload,
    InvalidValue,
    RetryLimitExceeded,
    TooManyMergedPersons,
    TracksUnavailable,
    UnknownPerson,
    UnknownSegment,
    UnknownShort,
    UnknownTrack,
    UploadIncomplete,
)
from apps.editing.domain.value_objects.artifact_name import validate_artifact_name
from apps.editing.domain.value_objects.end_card import EndCard
from apps.editing.domain.value_objects.person import Person, PersonTrack
from apps.editing.domain.value_objects.photo import CLIP_TYPES, PHOTO_TYPES, Photo
from apps.editing.domain.value_objects.post import Post
from apps.editing.domain.value_objects.prompt_note import PromptNote
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import (
    DIARY_KINDS,
    FailureCode,
    INPUT_KINDS,
    JobKind,
    MediaKind,
    PHOTO_KINDS,
    ProjectKind,
    ProjectStatus,
    SubtitleStyle,
)
from apps.editing.domain.value_objects.transcript import TranscriptSegment

S = ProjectStatus
MAX_FILENAME_LENGTH = 255
_VIDEO_CONTENT_TYPE = re.compile(r"video/[a-z0-9][a-z0-9.+-]{0,100}")
MAX_PROTAGONISTS = 20
MAX_PHOTOS = 5
TRAVEL_PHOTOS = (3, 20)  # 여행일지 사진 수(최소, 최대)
DIARY_ITEMS = (3, 20)  # 여행일지 영상·브이로그 입력(사진 + 클립) 수(최소, 최대)
DIARY_STYLES = {"travel": ProjectKind.TRAVEL_VIDEO, "vlog": ProjectKind.VLOG}
MAX_PROMPT_LENGTH = 500
# 주인공을 고른 뒤의 상태(실패 제외). 같은 선택을 다시 보내면 멱등 처리한다.
_AFTER_PROTAGONIST = (S.ANALYZING, S.AWAITING_TRANSCRIPT_REVIEW, S.PLANNING, S.RENDERING, S.DONE)
# 실패한 단계를 다시 시도할 때 돌아갈 상태
_STAGE_STATUS = {
    JobKind.PREPROCESS: S.PREPROCESSING,
    JobKind.ANALYZE: S.ANALYZING,
    JobKind.PLAN: S.PLANNING,
    JobKind.RENDER: S.RENDERING,
    JobKind.COMPOSE: S.PLANNING,
    JobKind.PROMO_RENDER: S.RENDERING,
    JobKind.DIARY_COMPOSE: S.PLANNING,
    JobKind.DIARY_RENDER: S.RENDERING,
}
_FAILURE_MESSAGES = {
    FailureCode.JOB_FAILED: "{stage} 단계 처리에 실패했습니다",
    FailureCode.LEASE_EXPIRED: "{stage} 단계 처리 시간이 초과되었습니다",
    FailureCode.WORKER_UNAVAILABLE: "지금 처리 서버가 응답하지 않아요. 잠시 뒤 다시 시도해 주세요",
    FailureCode.SOURCE_TOO_LONG: "영상이 너무 길어요. 60분 이하 영상을 올려 주세요",
    FailureCode.CLIPS_TOO_LONG: "영상이 너무 길어요. 클립은 3분, 합계 10분 이하로 올려 주세요",
}
# 같은 원본으로 다시 해도 같은 결과라 다시 시도를 막는 실패
_FINAL_FAILURES = (FailureCode.SOURCE_TOO_LONG, FailureCode.CLIPS_TOO_LONG)
# 사용자 잘못이 아니라 다시 시도 횟수를 쓰지 않는 실패(작업자가 대기 기한 안에 받지 않았다)
_FREE_RETRY_FAILURES = (FailureCode.WORKER_UNAVAILABLE,)


def _unique(ids: list[str], what: str) -> None:
    if len(set(ids)) != len(ids):
        raise InvalidValue(f"{what}가 중복된다")


def _first_thumbnail(tracks: Sequence[PersonTrack]) -> str | None:
    return next((t.thumbnail_name for t in tracks if t.thumbnail_name), None)


def _check_tracks(persons: Sequence[Person]) -> None:
    """트랙 목록은 모든 인물에 있거나 모두 없다(예전 작업자). 있으면 track_id가 겹치지 않고 인물마다 얼굴 썸네일이 있다."""
    given = [p.tracks is not None for p in persons]
    if any(given) and not all(given):
        raise InvalidValue("트랙 목록은 모든 인물에 있거나 모두 없어야 한다")
    _unique([t.track_id for p in persons for t in p.tracks or ()], "track_id")
    if any(p.tracks is not None and _first_thumbnail(p.tracks) is None for p in persons):
        raise InvalidValue("인물마다 썸네일이 있는 트랙이 하나 이상 있어야 한다")


class Project:
    """생성자는 `create()`와 ORM 매퍼(복원)만 쓴다."""

    def __init__(
        self,
        *,
        id: UUID,
        owner_id: UUID,
        filename: str,
        content_type: str,
        size_bytes: int,
        status: ProjectStatus,
        media_kind: MediaKind | None,
        persons: Sequence[Person],
        protagonist_person_ids: Sequence[str],
        blur_enabled: bool,
        transcript: Sequence[TranscriptSegment],
        shorts: Sequence[Short],
        end_card: EndCard | None,
        failure_code: FailureCode | None,
        failure_reason: str | None,
        failed_stage: JobKind | None,
        retry_count: int,
        created_at: datetime,
        updated_at: datetime,
        kind: ProjectKind = ProjectKind.VIDEO,
        prompt: str | None = None,
        photos: Sequence[Photo] = (),
        reframe_enabled: bool = True,
        rerender_failed_at: datetime | None = None,
        training_consent: bool = False,
        training_consent_at: datetime | None = None,
        training_consent_withdrawn_at: datetime | None = None,
        show_place: bool = False,
        prompt_note: PromptNote | None = None,
    ) -> None:
        self._id = id
        self._owner_id = owner_id
        self._filename = filename
        self._content_type = content_type
        self._size_bytes = size_bytes
        self._status = status
        self._media_kind = media_kind
        self._persons = tuple(persons)
        self._protagonist_person_ids = tuple(protagonist_person_ids)
        self._blur_enabled = blur_enabled
        self._transcript = tuple(transcript)
        self._shorts = tuple(shorts)
        self._end_card = end_card
        self._failure_code = failure_code
        self._failure_reason = failure_reason
        self._failed_stage = failed_stage
        self._retry_count = retry_count
        self._created_at = created_at
        self._updated_at = updated_at
        self._kind = kind
        self._prompt = prompt
        self._photos = tuple(photos)
        self._reframe_enabled = reframe_enabled
        self._rerender_failed_at = rerender_failed_at
        self._training_consent = training_consent
        self._training_consent_at = training_consent_at
        self._training_consent_withdrawn_at = training_consent_withdrawn_at
        self._show_place = show_place
        self._prompt_note = prompt_note

    @classmethod
    def create(
        cls,
        *,
        project_id: UUID,
        owner_id: UUID,
        filename: str,
        content_type: str,
        size_bytes: int,
        max_size_bytes: int,
        now: datetime,
        training_consent: bool = False,
        prompt: str | None = None,
    ) -> "Project":
        """prompt는 숏폼 지시 문장(선택)이다. 앞뒤 공백을 떼고 비면 None(지시 없음, 지금과 같은 동작)이다."""
        if not 1 <= len(filename) <= MAX_FILENAME_LENGTH:
            raise InvalidUpload("파일 이름은 1~255자여야 한다")
        if not _VIDEO_CONTENT_TYPE.fullmatch(content_type):
            raise InvalidUpload("영상 형식(video/*)이 아니다")
        if not 0 < size_bytes <= max_size_bytes:
            raise InvalidUpload(f"크기는 1~{max_size_bytes}바이트여야 한다")
        prompt = (prompt or "").strip() or None
        if prompt is not None and len(prompt) > MAX_PROMPT_LENGTH:
            raise InvalidUpload(f"지시 문장은 {MAX_PROMPT_LENGTH}자 이하여야 한다")
        return cls(
            id=project_id,
            owner_id=owner_id,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            status=S.AWAITING_UPLOAD,
            media_kind=None,
            persons=(),
            protagonist_person_ids=(),
            blur_enabled=False,
            transcript=(),
            shorts=(),
            end_card=None,
            failure_code=None,
            failure_reason=None,
            failed_stage=None,
            retry_count=0,
            created_at=now,
            updated_at=now,
            training_consent=training_consent,
            training_consent_at=now if training_consent else None,
            prompt=prompt,
        )

    @classmethod
    def create_photo(
        cls,
        *,
        project_id: UUID,
        owner_id: UUID,
        prompt: str,
        photos: Sequence[tuple[str, str, int]],
        max_photo_bytes: int,
        now: datetime,
    ) -> "Project":
        """photos는 (파일 이름, 형식, 크기) 1~5개. 저장 이름은 inputs/{순번}.{확장자}."""
        return cls._create_from_photos(project_id=project_id, owner_id=owner_id, prompt=prompt, photos=photos,
                                       count=(1, MAX_PHOTOS), max_photo_bytes=max_photo_bytes, now=now,
                                       kind=ProjectKind.PHOTO, blur_enabled=False, show_place=False)

    @classmethod
    def create_travel(
        cls,
        *,
        project_id: UUID,
        owner_id: UUID,
        prompt: str,
        photos: Sequence[tuple[str, str, int]],
        max_photo_bytes: int,
        now: datetime,
        show_place: bool,
        blur_enabled: bool,
    ) -> "Project":
        """여행일지. 사진 3~20개와 메모(prompt). show_place는 글·영상에 도시 이름을 쓸지, blur_enabled는
        주인공 말고 얼굴·번호판을 흐릴지다. 공백만 있는 메모는 빈 메모다."""
        if not prompt.strip():
            raise InvalidUpload(f"메모는 1~{MAX_PROMPT_LENGTH}자여야 한다")
        return cls._create_from_photos(project_id=project_id, owner_id=owner_id, prompt=prompt, photos=photos,
                                       count=TRAVEL_PHOTOS, max_photo_bytes=max_photo_bytes, now=now,
                                       kind=ProjectKind.TRAVEL, blur_enabled=blur_enabled, show_place=show_place)

    @classmethod
    def _create_from_photos(
        cls,
        *,
        project_id: UUID,
        owner_id: UUID,
        prompt: str,
        photos: Sequence[tuple[str, str, int]],
        count: tuple[int, int],
        max_photo_bytes: int,
        now: datetime,
        kind: ProjectKind,
        blur_enabled: bool,
        show_place: bool,
    ) -> "Project":
        if not 1 <= len(prompt) <= MAX_PROMPT_LENGTH:
            raise InvalidUpload(f"프롬프트는 1~{MAX_PROMPT_LENGTH}자여야 한다")
        low, high = count
        if not low <= len(photos) <= high:
            raise InvalidUpload(f"사진은 {low}~{high}장이어야 한다")
        items: list[Photo] = []
        for n, (filename, content_type, size) in enumerate(photos, start=1):
            if not 1 <= len(filename) <= MAX_FILENAME_LENGTH:
                raise InvalidUpload("파일 이름은 1~255자여야 한다")
            if content_type not in PHOTO_TYPES:
                raise InvalidUpload("사진 형식은 jpeg, png, webp만 된다")
            if not 0 < size <= max_photo_bytes:
                raise InvalidUpload(f"사진 크기는 1~{max_photo_bytes}바이트여야 한다")
            items.append(Photo(f"inputs/{n}.{PHOTO_TYPES[content_type]}", content_type, size))
        return cls._new_input_project(project_id=project_id, owner_id=owner_id, prompt=prompt, items=items,
                                      filename=photos[0][0], content_type="image/*", now=now, kind=kind,
                                      blur_enabled=blur_enabled, show_place=show_place)

    @classmethod
    def create_diary(
        cls,
        *,
        project_id: UUID,
        owner_id: UUID,
        style: str,
        prompt: str,
        items: Sequence[tuple[str, str, int]],
        max_photo_bytes: int,
        max_clip_bytes: int,
        max_total_bytes: int,
        now: datetime,
        show_place: bool | None = None,
        blur_enabled: bool = True,
    ) -> "Project":
        """여행일지 영상(style "travel")·브이로그(style "vlog"). items는 (파일 이름, 형식, 크기) 3~20개이고 클립이
        하나 이상이다. 메모는 여행일지 1~500자, 브이로그 0~500자. show_place를 주지 않으면 여행일지는 켜고 브이로그는 끈다."""
        if style not in DIARY_STYLES:
            raise InvalidUpload("style은 travel 또는 vlog여야 한다")
        low_prompt = 1 if style == "travel" else 0  # 공백만 있는 메모는 빈 메모다
        if not low_prompt <= len(prompt.strip()) or len(prompt) > MAX_PROMPT_LENGTH:
            raise InvalidUpload(f"메모는 {low_prompt}~{MAX_PROMPT_LENGTH}자여야 한다")
        low, high = DIARY_ITEMS
        if not low <= len(items) <= high:
            raise InvalidUpload(f"사진·영상은 {low}~{high}개여야 한다")
        inputs: list[Photo] = []
        for n, (filename, content_type, size) in enumerate(items, start=1):
            if not 1 <= len(filename) <= MAX_FILENAME_LENGTH:
                raise InvalidUpload("파일 이름은 1~255자여야 한다")
            types = CLIP_TYPES if content_type in CLIP_TYPES else PHOTO_TYPES
            if content_type not in types:
                raise InvalidUpload("형식은 사진 jpeg·png·webp, 영상 mp4·mov만 된다")
            limit = max_clip_bytes if types is CLIP_TYPES else max_photo_bytes
            if not 0 < size <= limit:
                raise InvalidUpload(f"{'영상' if types is CLIP_TYPES else '사진'} 크기는 1~{limit}바이트여야 한다")
            inputs.append(Photo(f"inputs/{n}.{types[content_type]}", content_type, size))
        if not any(p.is_clip for p in inputs):
            raise InvalidUpload("영상 클립이 하나 이상 있어야 한다")
        if sum(p.size_bytes for p in inputs) > max_total_bytes:
            raise InvalidUpload(f"전체 크기는 {max_total_bytes}바이트 이하여야 한다")
        return cls._new_input_project(project_id=project_id, owner_id=owner_id, prompt=prompt, items=inputs,
                                      filename=items[0][0], content_type="video/*", now=now, kind=DIARY_STYLES[style],
                                      blur_enabled=blur_enabled,
                                      show_place=style == "travel" if show_place is None else show_place)

    @classmethod
    def _new_input_project(
        cls,
        *,
        project_id: UUID,
        owner_id: UUID,
        prompt: str,
        items: Sequence[Photo],
        filename: str,
        content_type: str,
        now: datetime,
        kind: ProjectKind,
        blur_enabled: bool,
        show_place: bool,
    ) -> "Project":
        return cls(
            id=project_id,
            owner_id=owner_id,
            filename=filename,
            content_type=content_type,
            size_bytes=sum(p.size_bytes for p in items),
            status=S.AWAITING_UPLOAD,
            media_kind=None,
            persons=(),
            protagonist_person_ids=(),
            blur_enabled=blur_enabled,
            transcript=(),
            shorts=(),
            end_card=None,
            failure_code=None,
            failure_reason=None,
            failed_stage=None,
            retry_count=0,
            created_at=now,
            updated_at=now,
            kind=kind,
            prompt=prompt,
            photos=items,
            show_place=show_place,
        )

    # 저장소 키
    @property
    def source_key(self) -> str:
        return f"projects/{self._id}/source"

    def artifact_key(self, name: str) -> str:
        return f"projects/{self._id}/artifacts/{validate_artifact_name(name)}"

    # 상태 전이
    def _require(self, *allowed: ProjectStatus) -> None:
        if self._status not in allowed:
            raise InvalidStateTransition(f"현재 상태({self._status})에서 할 수 없는 동작")

    def _move(self, status: ProjectStatus, now: datetime) -> None:
        self._status = status
        self._updated_at = now

    def _require_kind(self, *kinds: ProjectKind) -> None:
        if self._kind not in kinds:
            raise InvalidStateTransition(f"{self._kind} 프로젝트에서 할 수 없는 동작")

    def set_training_consent(self, consent: bool, now: datetime) -> bool:
        """AI 개선(평가 세트·학습)에 쓰는 동의를 켜거나 끈다. 상태와 상관없이 언제든 된다.
        켜면 동의 시각을 남기고 철회 시각을 비운다. 끄면 철회 시각을 남기고 마지막 동의 시각은 둔다(기록).
        같은 값이면 바꾸지 않고 False."""
        if consent == self._training_consent:
            return False
        self._training_consent = consent
        if consent:
            self._training_consent_at = now
            self._training_consent_withdrawn_at = None
        else:
            self._training_consent_withdrawn_at = now
        self._updated_at = now
        return True

    def mark_uploaded(self, actual_size: int | None, now: datetime) -> None:
        self._require_kind(ProjectKind.VIDEO)
        self._require(S.AWAITING_UPLOAD)
        if actual_size is None or actual_size != self._size_bytes:
            raise UploadIncomplete("올린 파일 크기가 선언한 크기와 다르다")
        self._move(S.UPLOADED, now)

    def mark_photos_uploaded(self, actual_sizes: Sequence[int | None], now: datetime) -> None:
        self._require_kind(*INPUT_KINDS)
        self._require(S.AWAITING_UPLOAD)
        if list(actual_sizes) != [p.size_bytes for p in self._photos]:
            raise UploadIncomplete("올린 사진 크기가 선언한 크기와 다르다")
        self._move(S.UPLOADED, now)

    def start_composing(self, now: datetime) -> None:
        self._require_kind(*INPUT_KINDS)
        self._require(S.UPLOADED)
        self._move(S.PLANNING, now)

    def start_preprocessing(self, now: datetime) -> None:
        self._require_kind(ProjectKind.VIDEO)
        self._require(S.UPLOADED)
        self._move(S.PREPROCESSING, now)

    def record_preprocessing(self, media_kind: MediaKind, persons: Sequence[Person], now: datetime) -> None:
        self._require(S.PREPROCESSING)
        _unique([p.person_id for p in persons], "person_id")
        _check_tracks(persons)
        self._media_kind = media_kind
        self._persons = tuple(persons)
        self._move(S.AWAITING_PROTAGONIST, now)

    def _require_known(self, person_ids: Sequence[str]) -> None:
        _unique(list(person_ids), "person_id")
        if set(person_ids) - {p.person_id for p in self._persons}:
            raise UnknownPerson("없는 인물 id가 있다")

    def _groups_of(self, person_ids: Sequence[str]) -> list[str]:
        """id마다 속한 묶음(대표 id)을 처음 나온 순서로. 모르는 id는 그대로 둔다."""
        group = {p.person_id: p.group_id for p in self._persons}
        return list(dict.fromkeys(group.get(i, i) for i in person_ids))

    def _expand(self, person_ids: Sequence[str]) -> list[str]:
        """고른 id가 속한 묶음의 원래 인물 id 전부. render는 faces.json의 원래 id로 블러를 정한다."""
        expanded: list[str] = []
        for g in self._groups_of(person_ids):
            members = [p.person_id for p in self._persons if p.group_id == g] or [g]
            expanded += [m for m in members if m not in expanded]
        return expanded

    def merge_persons(self, person_ids: Sequence[str], now: datetime) -> bool:
        """고른 인물(이 속한 묶음)을 한 인물로 합친다. 대표는 목록 앞쪽 인물. 이미 한 묶음이면 False."""
        self._require(S.AWAITING_PROTAGONIST)
        if len(person_ids) < 2:
            raise InvalidValue("합칠 인물은 2명 이상이어야 한다")
        self._require_known(person_ids)
        groups = set(self._groups_of(person_ids))
        if len(groups) == 1:
            return False
        if sum(p.group_id in groups for p in self._persons) > MAX_PROTAGONISTS:
            raise TooManyMergedPersons(f"한 인물로 합칠 수 있는 원래 인물은 {MAX_PROTAGONISTS}명까지다")
        target = next(p.person_id for p in self._persons if p.person_id in groups)
        self._persons = tuple(replace(p, merged_into=target) if p.group_id in groups and p.person_id != target else p
                              for p in self._persons)
        self._updated_at = now
        return True

    def split_person(self, track_ids: Sequence[str], now: datetime) -> bool:
        """한 인물의 트랙 일부를 떼어 새 인물(s1, s2…)로 만든다. 새 인물은 떼어 낸 인물 바로 뒤에 서고 묶음 밖에 따로 선다.

        떼는 쪽과 남는 쪽 모두 얼굴 썸네일이 있는 트랙이 하나 이상이어야 한다. 나눠 만든 인물의 트랙 전부를 다시 보내면
        (같은 요청의 재전송) 바꾸지 않고 False."""
        self._require(S.AWAITING_PROTAGONIST)
        if any(p.tracks is None for p in self._persons):  # 인물이 없으면 아래에서 UnknownTrack
            raise TracksUnavailable("이 영상은 인물별 트랙 목록이 없어 인물을 나눌 수 없다")
        if not track_ids:
            raise InvalidValue("나눌 트랙이 하나 이상 있어야 한다")
        _unique(list(track_ids), "track_id")
        owner = {t.track_id: p.person_id for p in self._persons for t in self.tracks_of(p.person_id)}
        if set(track_ids) - set(owner):
            raise UnknownTrack("없는 트랙 id가 있다")
        sources = {owner[t] for t in track_ids}
        if len(sources) != 1:
            raise InvalidValue("한 번에 한 인물의 트랙만 나눌 수 있다")
        source = self._person(sources.pop())
        current = self.tracks_of(source.person_id)
        moved = tuple(t for t in current if t.track_id in set(track_ids))
        rest = tuple(t for t in current if t.track_id not in set(track_ids))
        if not rest and source.split_from is not None:
            return False
        if _first_thumbnail(moved) is None or _first_thumbnail(rest) is None:
            raise InvalidValue("나누는 쪽과 남는 쪽 모두 얼굴이 보이는 트랙이 하나 이상 있어야 한다")
        ids = {p.person_id for p in self._persons}
        new_id = next(f"s{n}" for n in range(1, len(ids) + 2) if f"s{n}" not in ids)
        new = Person(new_id, _first_thumbnail(moved), tracks=moved, split_from=source.person_id)
        persons = []
        for p in self._persons:
            if p.person_id != source.person_id:
                persons.append(p)
                continue
            if p.split_from is not None:  # 나눠 만든 인물은 트랙을 직접 줄인다(작업자가 만든 인물은 그대로 두고 계산한다)
                p = replace(p, tracks=rest, thumbnail_name=_first_thumbnail(rest))
            persons += [p, new]
        self._persons = tuple(persons)
        self._updated_at = now
        return True

    def reset_persons(self, now: datetime) -> bool:
        """합치고 나눈 인물을 전처리가 묶은 그대로 되돌린다. 합치거나 나눈 것이 없으면 False."""
        self._require(S.AWAITING_PROTAGONIST)
        if all(p.merged_into is None and p.split_from is None for p in self._persons):
            return False
        self._persons = tuple(replace(p, merged_into=None) for p in self._persons if p.split_from is None)
        self._updated_at = now
        return True

    def select_protagonist(self, person_ids: Sequence[str], blur_enabled: bool, now: datetime,
                           reframe_enabled: bool = True) -> bool:
        """여러 id를 고르면 같은 인물로 합친다. 합친 인물을 고르면 그 묶음의 원래 id가 모두 주인공이다.
        이미 같은 값으로 골랐으면 바꾸지 않고 False."""
        if self._status in _AFTER_PROTAGONIST:
            if (sorted(self._expand(person_ids)) == sorted(self._protagonist_person_ids)
                    and blur_enabled == self._blur_enabled and reframe_enabled == self._reframe_enabled):
                return False
            raise InvalidStateTransition(f"이미 다른 주인공을 골랐다({self._status})")
        self._require(S.AWAITING_PROTAGONIST)
        self._require_known(person_ids)
        expanded = self._expand(person_ids)
        if len(expanded) > MAX_PROTAGONISTS:  # 작업자 계약의 상한은 펼친 원래 id 수다
            raise InvalidValue(f"주인공 id는 {MAX_PROTAGONISTS}개 이하여야 한다")
        self._protagonist_person_ids = tuple(expanded)
        self._blur_enabled = blur_enabled
        self._reframe_enabled = reframe_enabled
        self._move(S.ANALYZING, now)
        return True

    def record_analysis(self, transcript: Sequence[TranscriptSegment], now: datetime) -> None:
        self._require(S.ANALYZING)
        _unique([s.segment_id for s in transcript], "segment_id")
        if self._media_kind == MediaKind.SILENT:
            if transcript:
                raise InvalidValue("silent 영상에는 자막이 없어야 한다")
            self._move(S.PLANNING, now)
            return
        self._transcript = tuple(transcript)
        self._move(S.AWAITING_TRANSCRIPT_REVIEW, now)

    def confirm_transcript(self, edits: Mapping[str, str], now: datetime, end_card: EndCard | None = None) -> None:
        self._require(S.AWAITING_TRANSCRIPT_REVIEW)
        unknown = set(edits) - {s.segment_id for s in self._transcript}
        if unknown:
            raise UnknownSegment("없는 세그먼트 id가 있다")
        self._transcript = tuple(
            TranscriptSegment(s.segment_id, s.start, s.end, edits.get(s.segment_id, s.text))
            for s in self._transcript
        )
        self._end_card = end_card
        self._move(S.PLANNING, now)

    def record_plan(self, shorts: Sequence[Short], now: datetime, prompt_note: PromptNote | None = None) -> None:
        """prompt_note는 지시 문장을 얼마나 따랐는지다. 다시 돌린 plan은 새 결과로 덮는다(없으면 비운다)."""
        self._require(S.PLANNING)
        if not shorts:
            raise InvalidValue("숏폼이 하나 이상 있어야 한다")
        _unique([s.short_id for s in shorts], "short_id")
        if [s.index for s in shorts] != list(range(len(shorts))):
            raise InvalidValue("index는 0부터 순서대로여야 한다")
        self._shorts = tuple(shorts)
        self._prompt_note = prompt_note
        self._move(S.RENDERING, now)

    def record_render(self, outputs: Mapping[str, str], now: datetime,
                      durations: Mapping[str, float] | None = None,
                      edls: Mapping[str, Mapping[str, Any]] | None = None,
                      styles: Mapping[str, SubtitleStyle] | None = None) -> None:
        """일부 숏폼만 다시 만든 결과도 받는다. 반영한 뒤 모든 숏폼에 출력이 있어야 한다.

        durations에 길이가 있는 숏폼은 end를 start + 길이로 바꾼다. edls는 그 작업이 렌더한 edl(작업 payload)이고,
        출력이 온 숏폼의 edl을 이것으로 바꾼다(훅 제목 고침은 결과 영상이 나온 뒤에야 반영된다). styles도 같다."""
        self._require(S.RENDERING)
        if not outputs:  # 빈 결과로 done이 되면 다시 만들지 않은 영상이 새 제목인 척 남는다
            raise InvalidValue("출력이 하나 이상 있어야 한다")
        ids = {s.short_id for s in self._shorts}
        missing = {s.short_id for s in self._shorts if s.output_name is None} - set(outputs)
        if set(outputs) - ids or missing:
            raise InvalidValue(f"출력이 숏폼과 맞지 않는다: {sorted((set(outputs) - ids) | missing)}")
        for name in outputs.values():
            validate_artifact_name(name)
        durations = durations or {}
        edls = edls or {}
        styles = styles or {}
        updated = []
        for s in self._shorts:
            if s.short_id in outputs:
                s = s.with_output(outputs[s.short_id], now)
                if s.short_id in edls:
                    s = replace(s, edl=edls[s.short_id])
                if s.short_id in styles:
                    s = replace(s, style=styles[s.short_id])
                if s.short_id in durations:
                    s = replace(s, end=s.start + durations[s.short_id])
            updated.append(s)
        self._shorts = tuple(updated)
        self._rerender_failed_at = None
        self._move(S.DONE, now)

    def edit_hook_title(self, short_id: str, hook_title: str, now: datetime) -> Short | None:
        """완성된 숏폼 하나의 훅 제목을 고쳐 다시 만들기로 간다. 다시 렌더할 숏폼(고친 edl)을 돌려준다.

        저장된 숏폼은 바꾸지 않는다: 새 제목은 재렌더 결과가 오면 record_render가 반영하고, 실패하면 예전
        영상·제목이 그대로 남아 서로 맞는다. 같은 값이면 아무것도 바꾸지 않고 None."""
        target = self._short_to_rerender(short_id)
        if target.edl.get("hook_title") == hook_title:
            return None
        self._start_rerender(now)
        return replace(target, edl={**target.edl, "hook_title": hook_title})

    def edit_subtitle_style(self, short_id: str, style: SubtitleStyle, now: datetime) -> Short | None:
        """완성된 숏폼 하나의 자막 스타일을 바꿔 다시 만들기로 간다. 훅 제목 고침과 같은 규칙이다.

        영상 프로젝트만: 사진 프로젝트의 promo_render는 숏폼 style을 쓰지 않는다."""
        self._require_kind(ProjectKind.VIDEO)
        target = self._short_to_rerender(short_id)
        if target.style == style:
            return None
        self._start_rerender(now)
        return replace(target, style=style)

    def edit_post(self, short_id: str, post: Post, now: datetime) -> None:
        """결과 영상이 있는 숏폼(done, 재렌더 중)의 글을 통째로 바꾼다. 영상은 다시 만들지 않는다.

        재렌더 결과가 와도 record_render는 지금 숏폼에 출력만 덮으므로 고친 글이 남는다."""
        target = self.finished_short(short_id)
        self._shorts = tuple(replace(s, post=post) if s is target else s for s in self._shorts)
        self._updated_at = now

    def finished_short(self, short_id: str) -> Short:
        """결과 영상이 있는 숏폼. done이거나, 재렌더 중이라 예전 영상이 남아 있을 때만 있다(평가·다운로드 기록)."""
        if not (self._status == S.DONE or self._is_rerendering()):
            raise InvalidStateTransition(f"결과 영상이 아직 없다({self._status})")
        target = next((s for s in self._shorts if s.short_id == short_id), None)
        if target is None:
            raise UnknownShort("없는 숏폼 id다")
        return target

    def _short_to_rerender(self, short_id: str) -> Short:
        self._require(S.DONE)
        target = next((s for s in self._shorts if s.short_id == short_id), None)
        if target is None:
            raise UnknownShort("없는 숏폼 id다")
        return target

    def _start_rerender(self, now: datetime) -> None:
        self._rerender_failed_at = None
        self._move(S.RENDERING, now)

    def _is_rerendering(self) -> bool:
        """훅 제목·자막 스타일 고침으로 다시 만드는 중인지. 처음 렌더는 출력이 없고, 재렌더는 모든 숏폼에 예전 출력이 있다."""
        return self._status == S.RENDERING and bool(self._shorts) and all(s.output_name for s in self._shorts)

    def fail(self, code: FailureCode, stage: JobKind, now: datetime) -> None:
        """사용자에게 보여 줄 문구만 남긴다. 작업자 오류 원문은 Job.last_error에 있다.

        재렌더(훅 제목 고침)가 실패하면 failed가 아니라 done으로 돌아가 예전 결과를 그대로 두고
        rerender_failed_at만 남긴다. 재시도 횟수도 쓰지 않는다."""
        if self._status in (S.DONE, S.FAILED):
            raise InvalidStateTransition(f"이미 끝난 프로젝트({self._status})")
        if self._is_rerendering():
            self._rerender_failed_at = now
            self._move(S.DONE, now)
            return
        self._failure_code = code
        self._failure_reason = _FAILURE_MESSAGES[code].format(stage=stage)
        self._failed_stage = stage
        self._move(S.FAILED, now)

    def retry(self, now: datetime, max_retries: int) -> JobKind:
        """실패한 단계의 상태로 되돌리고 그 단계를 돌려준다. 프로젝트마다 max_retries번까지다.

        worker_unavailable 실패는 횟수를 세지도, 막지도 않는다."""
        self._require(S.FAILED)
        stage = self._failed_stage
        if stage is None:  # 마이그레이션 전부터 실패였던 행
            raise InvalidStateTransition("실패한 단계를 알 수 없어 재시도할 수 없다")
        if self._failure_code in _FINAL_FAILURES:
            raise InvalidStateTransition(f"다시 시도할 수 없는 실패다({self._failure_code})")
        free = self._failure_code in _FREE_RETRY_FAILURES
        if not free and self._retry_count >= max_retries:  # 사용자에게 그대로 보여 주는 문구
            what = "사진" if self._kind in PHOTO_KINDS else "사진·영상" if self._kind in DIARY_KINDS else "영상"
            raise RetryLimitExceeded(f"다시 시도는 {max_retries}번까지 할 수 있어요. {what}을 다시 올려 주세요.")
        if not free:
            self._retry_count += 1
        self._failure_code = None
        self._failure_reason = None
        self._failed_stage = None
        self._move(_STAGE_STATUS[stage], now)
        return stage

    # 읽기 전용
    @property
    def kind(self) -> ProjectKind:
        return self._kind

    @property
    def prompt(self) -> str | None:
        return self._prompt

    @property
    def prompt_note(self) -> PromptNote | None:
        """영상 프로젝트에서 plan이 지시 문장을 얼마나 따랐는지. 지시가 없거나 옛 작업자면 None."""
        return self._prompt_note

    @property
    def show_place(self) -> bool:
        """여행일지에서 도시 이름을 글·영상에 쓸지. 다른 종류는 False."""
        return self._show_place

    @property
    def photos(self) -> tuple[Photo, ...]:
        return self._photos

    @property
    def id(self) -> UUID:
        return self._id

    @property
    def owner_id(self) -> UUID:
        """만든 사용자(identity_users.id). BC 간 참조라 ID만 둔다."""
        return self._owner_id

    @property
    def filename(self) -> str:
        return self._filename

    @property
    def content_type(self) -> str:
        return self._content_type

    @property
    def size_bytes(self) -> int:
        return self._size_bytes

    @property
    def status(self) -> ProjectStatus:
        return self._status

    @property
    def media_kind(self) -> MediaKind | None:
        return self._media_kind

    @property
    def persons(self) -> tuple[Person, ...]:
        """전처리가 묶은 인물 전부(합친 인물 포함)."""
        return self._persons

    def _person(self, person_id: str) -> Person:
        found = next((p for p in self._persons if p.person_id == person_id), None)
        if found is None:
            raise UnknownPerson("없는 인물 id다")
        return found

    def tracks_of(self, person_id: str) -> tuple[PersonTrack, ...]:
        """인물의 지금 트랙(목록 순서). 작업자가 만든 인물은 나눠 간 트랙을 뺀 것. 트랙 목록이 없는 예전 결과는 빈 튜플."""
        person = self._person(person_id)
        if person.split_from is not None:
            return person.tracks or ()
        taken = {t.track_id for p in self._persons if p.split_from is not None for t in p.tracks or ()}
        return tuple(t for t in person.tracks or () if t.track_id not in taken)

    def thumbnail_of(self, person_id: str) -> str:
        """인물 썸네일 산출물 이름. 트랙을 떼어 냈으면 원래 썸네일이 떼어 낸 얼굴일 수 있어 남은 첫 썸네일 트랙의 것."""
        person = self._person(person_id)
        tracks = self.tracks_of(person_id)
        if person.tracks is None or tracks == person.tracks:
            return person.thumbnail_name
        return _first_thumbnail(tracks) or person.thumbnail_name

    def protagonist_targets(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """작업자에게 보낼 주인공 (person_id들, track_id들). 트랙을 떼어 내지 않은 작업자 인물은 person_id로, 나눈 인물과
        트랙을 떼어 낸 인물은 지금 트랙 id로 보낸다. 떼어 낸 인물의 person_id를 보내면 작업자가 떼어 낸 낯선 트랙(과
        near_person_id가 그 인물인 트랙)을 흐리지 않기 때문이다."""
        person_ids: list[str] = []
        track_ids: list[str] = []
        for pid in self._protagonist_person_ids:
            person = self._person(pid)
            tracks = self.tracks_of(pid)
            if person.split_from is None and (person.tracks is None or tracks == person.tracks):
                person_ids.append(pid)
            else:
                track_ids += [t.track_id for t in tracks]
        return tuple(person_ids), tuple(track_ids)

    def members_of(self, person_id: str) -> tuple[Person, ...]:
        """보이는 인물(대표) 묶음의 원래 인물들, 목록 순서. 합치지 않은 인물은 자기 자신만."""
        return tuple(p for p in self._persons if p.group_id == person_id)

    @property
    def visible_persons(self) -> tuple[Person, ...]:
        """사용자에게 보이는 인물: 다른 인물에 합쳐 넣지 않은 인물(묶음의 대표)."""
        return tuple(p for p in self._persons if p.merged_into is None)

    @property
    def protagonist_person_ids(self) -> tuple[str, ...]:
        return self._protagonist_person_ids

    @property
    def blur_enabled(self) -> bool:
        return self._blur_enabled

    @property
    def reframe_enabled(self) -> bool:
        """주인공 얼굴을 따라 9:16으로 꽉 차게 자를지(docs/design/worker-reframe.md 5장). 기본 참."""
        return self._reframe_enabled

    @property
    def transcript(self) -> tuple[TranscriptSegment, ...]:
        return self._transcript

    @property
    def shorts(self) -> tuple[Short, ...]:
        return self._shorts

    @property
    def end_card(self) -> EndCard | None:
        return self._end_card

    @property
    def failure_code(self) -> FailureCode | None:
        return self._failure_code

    @property
    def failure_reason(self) -> str | None:
        return self._failure_reason

    @property
    def failed_stage(self) -> JobKind | None:
        return self._failed_stage

    @property
    def retry_count(self) -> int:
        return self._retry_count

    @property
    def rerender_failed_at(self) -> datetime | None:
        """마지막 훅 제목 고침(재렌더)이 실패한 시각. 다시 고치거나 렌더가 성공하면 None."""
        return self._rerender_failed_at

    def retries_left(self, max_retries: int) -> int:
        """사용자가 더 할 수 있는 다시 시도 횟수. 다시 해도 같은 결과인 실패는 0.
        횟수를 쓰지 않는 실패(worker_unavailable)는 횟수를 다 썼어도 이번 다시 시도는 되므로 1 이상이다."""
        if self._failure_code in _FINAL_FAILURES:
            return 0
        left = max(0, max_retries - self._retry_count)
        return max(1, left) if self._failure_code in _FREE_RETRY_FAILURES else left

    @property
    def training_consent(self) -> bool:
        return self._training_consent

    @property
    def training_consent_at(self) -> datetime | None:
        return self._training_consent_at

    @property
    def training_consent_withdrawn_at(self) -> datetime | None:
        return self._training_consent_withdrawn_at

    @property
    def created_at(self) -> datetime:
        return self._created_at

    @property
    def updated_at(self) -> datetime:
        return self._updated_at
