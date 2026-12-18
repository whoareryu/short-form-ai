"""Project ↔ ORM 변환."""

import logging
from datetime import datetime
from typing import Any

from apps.editing.adapter.outbound.orms.project_orm import ProjectOrm
from apps.editing.domain.entities.project import Project
from apps.editing.domain.value_objects.end_card import EndCard
from apps.editing.domain.value_objects.person import Person, PersonTrack
from apps.editing.domain.value_objects.photo import Photo
from apps.editing.domain.value_objects.post import Post, PostSection
from apps.editing.domain.value_objects.prompt_note import PromptNote, PromptNoteStatus
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind, MediaKind, ProjectKind, ProjectStatus, SubtitleStyle
from apps.editing.domain.value_objects.transcript import TranscriptSegment

logger = logging.getLogger(__name__)


def _failure_code(value: str) -> FailureCode:
    """롤백한 예전 이미지가 새 실패 코드를 읽어도 500이 나지 않게 모르는 값은 일반 실패로 읽는다."""
    try:
        return FailureCode(value)
    except ValueError:
        logger.warning("모르는 실패 코드 %r를 job_failed로 읽는다", value)
        return FailureCode.JOB_FAILED


def _post_to_dict(p: Post) -> dict[str, Any]:
    return {
        "title": p.title,
        "caption": p.caption,
        "hashtags": list(p.hashtags),
        "body": p.body,
        "sections": None if p.sections is None else [{"heading": s.heading, "text": s.text} for s in p.sections],
    }


def _post_from_dict(d: dict[str, Any]) -> Post:
    sections = d.get("sections")
    return Post(d["title"], d["caption"], d["hashtags"], d.get("body"),
                None if sections is None else [PostSection(s["heading"], s["text"]) for s in sections])


def _short_to_dict(s: Short) -> dict[str, Any]:
    """글이 없으면 post 키를 두지 않아 예전 모양 그대로 둔다."""
    d = {
        "short_id": s.short_id,
        "index": s.index,
        "title": s.title,
        "style": s.style.value,
        "start": float(s.start),
        "end": float(s.end),
        "edl": dict(s.edl),
        "output_name": s.output_name,
        "rendered_at": s.rendered_at.isoformat() if s.rendered_at else None,
    }
    if s.post is not None:
        d["post"] = _post_to_dict(s.post)
    return d


def _short_from_dict(d: dict[str, Any]) -> Short:
    return Short(
        short_id=d["short_id"],
        index=d["index"],
        title=d["title"],
        style=SubtitleStyle(d["style"]),
        start=d["start"],
        end=d["end"],
        edl=d["edl"],
        output_name=d["output_name"],
        rendered_at=datetime.fromisoformat(d["rendered_at"]) if d.get("rendered_at") else None,  # 예전 행에는 없다
        post=_post_from_dict(d["post"]) if d.get("post") else None,  # 예전 행에는 없다
    )


def _person_to_dict(p: Person) -> dict[str, Any]:
    """없는 값은 키를 두지 않아 예전 모양 그대로 둔다(merged_into는 합친 인물에만, split_from은 나눈 인물에만,
    tracks는 트랙 목록을 준 작업자 결과에만)."""
    d: dict[str, Any] = {"person_id": p.person_id, "thumbnail_name": p.thumbnail_name}
    if p.merged_into is not None:
        d["merged_into"] = p.merged_into
    if p.split_from is not None:
        d["split_from"] = p.split_from
    if p.tracks is not None:
        d["tracks"] = [{"track_id": t.track_id, "thumbnail_name": t.thumbnail_name} for t in p.tracks]
    return d


def _person_from_dict(d: dict[str, Any]) -> Person:
    tracks = d.get("tracks")
    return Person(d["person_id"], d["thumbnail_name"], d.get("merged_into"),
                  tracks=None if tracks is None else tuple(PersonTrack(t["track_id"], t["thumbnail_name"]) for t in tracks),
                  split_from=d.get("split_from"))


def to_orm(project: Project) -> ProjectOrm:
    return ProjectOrm(
        id=project.id,
        owner_id=project.owner_id,
        filename=project.filename,
        content_type=project.content_type,
        size_bytes=project.size_bytes,
        status=project.status.value,
        media_kind=project.media_kind.value if project.media_kind else None,
        persons=[_person_to_dict(p) for p in project.persons],
        protagonist_person_ids=list(project.protagonist_person_ids),
        blur_enabled=project.blur_enabled,
        reframe_enabled=project.reframe_enabled,
        transcript=[
            {"segment_id": s.segment_id, "start": float(s.start), "end": float(s.end), "text": s.text}
            for s in project.transcript
        ],
        shorts=[_short_to_dict(s) for s in project.shorts],
        end_card=(
            {"channel_name": project.end_card.channel_name, "video_url": project.end_card.video_url}
            if project.end_card else None
        ),
        kind=project.kind.value,
        prompt=project.prompt,
        prompt_note=(
            {"status": project.prompt_note.status.value, "note": project.prompt_note.note}
            if project.prompt_note else None
        ),
        show_place=project.show_place,
        photos=[{"name": p.name, "content_type": p.content_type, "size_bytes": p.size_bytes} for p in project.photos],
        failure_code=project.failure_code.value if project.failure_code else None,
        failure_reason=project.failure_reason,
        failed_stage=project.failed_stage.value if project.failed_stage else None,
        retry_count=project.retry_count,
        rerender_failed_at=project.rerender_failed_at,
        training_consent=project.training_consent,
        training_consent_at=project.training_consent_at,
        training_consent_withdrawn_at=project.training_consent_withdrawn_at,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def to_entity(row: ProjectOrm) -> Project:
    return Project(
        id=row.id,
        owner_id=row.owner_id,
        filename=row.filename,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        status=ProjectStatus(row.status),
        media_kind=MediaKind(row.media_kind) if row.media_kind else None,
        persons=[_person_from_dict(p) for p in row.persons],
        protagonist_person_ids=row.protagonist_person_ids,
        blur_enabled=row.blur_enabled,
        reframe_enabled=row.reframe_enabled,
        transcript=[TranscriptSegment(s["segment_id"], s["start"], s["end"], s["text"]) for s in row.transcript],
        shorts=[_short_from_dict(s) for s in row.shorts],
        end_card=EndCard(row.end_card["channel_name"], row.end_card["video_url"]) if row.end_card else None,
        kind=ProjectKind(row.kind),
        prompt=row.prompt,
        prompt_note=(
            PromptNote(PromptNoteStatus(row.prompt_note["status"]), row.prompt_note["note"]) if row.prompt_note else None
        ),
        show_place=row.show_place,
        photos=tuple(Photo(p["name"], p["content_type"], p["size_bytes"]) for p in row.photos),
        failure_code=_failure_code(row.failure_code) if row.failure_code else None,
        failure_reason=row.failure_reason,
        failed_stage=JobKind(row.failed_stage) if row.failed_stage else None,
        retry_count=row.retry_count,
        rerender_failed_at=row.rerender_failed_at,
        training_consent=row.training_consent,
        training_consent_at=row.training_consent_at,
        training_consent_withdrawn_at=row.training_consent_withdrawn_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
