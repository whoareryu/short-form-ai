"""editing 유스케이스들이 함께 쓰는 단계: 프로젝트 찾기, 작업 넣기, 실패 정리, 작업 payload 만들기.

프로젝트 유스케이스와 작업자 유스케이스가 모두 쓴다. 유스케이스 모듈끼리 서로 import하지 않도록 여기에 둔다.
"""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

from apps.editing.app.dtos.feedback_dtos import ShortFeedbackDto
from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.entities.short_feedback import ShortFeedback
from apps.editing.domain.value_objects.short import Short
from apps.editing.domain.errors import (
    DailyProjectLimitReached,
    InvalidStateTransition,
    ProjectNotFound,
    ServiceBusy,
    TooManyActiveProjects,
)
from apps.editing.domain.value_objects.statuses import FailureCode, JobKind, MediaKind, ProjectKind, ProjectStatus
from apps.editing.domain.value_objects.transcript import TranscriptSegment


def load_project(projects: ProjectRepository, project_id: UUID, *, for_update: bool = False,
                 owner_id: UUID | None = None) -> Project:
    """owner_id를 주면 그 사용자의 프로젝트만 찾는다. 남의 프로젝트도 '없음'으로 답해 존재를 알리지 않는다."""
    project = projects.get(project_id, for_update=for_update)
    if project is None or (owner_id is not None and project.owner_id != owner_id):
        raise ProjectNotFound("프로젝트 없음")
    return project


def ensure_can_start_work(projects: ProjectRepository, owner_id: UUID, settings: EditingSettings) -> None:
    """사용자 진행 중 한도. 작업자 단계로 넘어가는 전이(업로드 완료, 주인공 선택, 자막 확정, 훅 제목 고침,
    재시도) 직전에, 그 프로젝트가 아직 진행 중으로 세지 않는 상태일 때 부른다. 먼저 lock_owner를 잡는다."""
    if projects.count_active_by_owner(owner_id) >= settings.max_active_projects_per_user:
        raise TooManyActiveProjects(
            f"진행 중인 프로젝트가 {settings.max_active_projects_per_user}개예요. 하나가 끝난 뒤 다시 시도해 주세요")


def ensure_can_create_project(projects: ProjectRepository, owner_id: UUID, now: datetime,
                              settings: EditingSettings) -> None:
    """사용자 한도(진행 중 수, 최근 24시간 생성 수)와 서비스 전체 진행 중 상한. 문구는 화면이 오류 이름으로 다시 만든다.
    먼저 lock_owner를 잡는다. 전체 상한은 사용자마다 잠그므로 동시 요청 수만큼 넘칠 수 있다."""
    ensure_can_start_work(projects, owner_id, settings)
    if projects.count_created_by_owner_since(owner_id, now - timedelta(days=1)) >= settings.max_daily_projects_per_user:
        raise DailyProjectLimitReached(
            f"24시간에 프로젝트를 {settings.max_daily_projects_per_user}개까지 만들 수 있어요")
    if projects.count_active() >= settings.max_active_projects_total:
        raise ServiceBusy("지금 이용자가 많아요. 잠시 뒤 다시 시도해 주세요")


def worker_alive(jobs: JobRepository, now: datetime, settings: EditingSettings) -> bool:
    """최근 worker_alive_seconds 안에 받힌 작업이 있거나(/health의 worker_last_claimed_at과 같은 값) 리스가 남은
    작업이 있으면 작업자가 살아 있다. 그때는 줄이 밀린 것이라 대기 기한으로 실패시키지 않는다."""
    last = jobs.last_claimed_at()
    if last is not None and last >= now - timedelta(seconds=settings.worker_alive_seconds):
        return True
    return jobs.has_live_lease(now)


def enqueue_job(jobs: JobRepository, project: Project, kind: JobKind, payload: dict,
                clock: Clock, settings: EditingSettings) -> None:
    jobs.add(Job.enqueue(job_id=uuid4(), project_id=project.id, kind=kind, payload=payload,
                         max_attempts=settings.job_max_attempts, now=clock.now()))


def fail_project(projects: ProjectRepository, job: Job, code: FailureCode, now) -> None:
    project = load_project(projects, job.project_id, for_update=True)
    if project.status in (ProjectStatus.DONE, ProjectStatus.FAILED):
        return  # 이미 끝난 프로젝트는 그대로 둔다(작업 정리가 막히지 않게)
    project.fail(code, job.kind, now)
    projects.save(project)


def reap_expired_job(projects: ProjectRepository, jobs: JobRepository, job: Job, now) -> None:
    """리스가 만료되고 시도가 소진된 작업을 실패로 정리하고 프로젝트도 실패시킨다."""
    job.expire(now)
    jobs.save(job)
    fail_project(projects, job, FailureCode.LEASE_EXPIRED, now)


def reap_queue_timed_out_job(projects: ProjectRepository, jobs: JobRepository, job: Job, now,
                             timeout_seconds: int) -> None:
    """대기 기한을 넘긴 queued 작업을 실패로 정리하고 프로젝트도 실패시킨다(작업자가 없을 때, worker_alive가 거짓)."""
    job.time_out_in_queue(now, timeout_seconds)
    jobs.save(job)
    fail_project(projects, job, FailureCode.WORKER_UNAVAILABLE, now)


def reap_stale_jobs_for_project(projects: ProjectRepository, jobs: JobRepository, project_id: UUID, now,
                                settings: EditingSettings) -> None:
    """조회 때 그 프로젝트의 리스 만료·소진 작업과, 작업자가 살아 있지 않으면 대기 기한을 넘긴 작업을 정리한다."""
    expired = jobs.expired_exhausted_for_project(project_id, now)
    if expired is not None:
        reap_expired_job(projects, jobs, expired, now)
    if worker_alive(jobs, now, settings):
        return
    stale = jobs.queue_timed_out_for_project(project_id, now, settings.job_queue_timeout_seconds)
    if stale is not None:
        reap_queue_timed_out_job(projects, jobs, stale, now, settings.job_queue_timeout_seconds)


def transcript_payload(segments: tuple[TranscriptSegment, ...]) -> list[dict]:
    return [{"segment_id": s.segment_id, "start": s.start, "end": s.end, "text": s.text} for s in segments]


def media_kind_of(project: Project) -> MediaKind:
    """전처리가 끝나야 영상 종류가 정해진다. 그 전에 부르면 상태가 꼬인 것이다."""
    if project.media_kind is None:
        raise InvalidStateTransition(f"영상 종류가 아직 없다({project.status})")
    return project.media_kind


def protagonist_payload(project: Project) -> dict:
    """작업자에게 보낼 주인공(계약 3장). 트랙을 떼어 낸 인물·나눈 인물은 person_id가 아니라 트랙 id로 보낸다."""
    person_ids, track_ids = project.protagonist_targets()
    return {"protagonist_person_ids": list(person_ids), "protagonist_track_ids": list(track_ids)}


def plan_payload(project: Project) -> dict:
    """숏폼 지시 문장(prompt)은 있을 때만 넣는다. 없으면 지금과 같은 payload이고 작업자는 null로 읽는다."""
    card = project.end_card
    payload = {
        "media_kind": media_kind_of(project).value,
        "transcript": transcript_payload(project.transcript),
        "end_card": {"channel_name": card.channel_name if card else None, "video_url": card.video_url if card else None},
        # 리프레이밍(주인공 얼굴을 따라 자르기)은 plan이 EDL reframe으로 계산한다(docs/design/worker-reframe.md 4.1)
        **protagonist_payload(project),
        "reframe_enabled": project.reframe_enabled,
    }
    if project.prompt is not None:
        payload["prompt"] = project.prompt
    return payload


def render_payload(project: Project, shorts: tuple[Short, ...]) -> dict:
    """처음 렌더는 모든 숏폼을, 훅 제목을 고친 재렌더는 그 숏폼 하나만 담는다."""
    return {
        **protagonist_payload(project),
        "blur_enabled": project.blur_enabled,
        "shorts": [
            {"short_id": s.short_id, "index": s.index, "title": s.title, "style": s.style.value,
             "start": s.start, "end": s.end, "edl": dict(s.edl)}
            for s in shorts
        ],
    }


def clean_photo_names(project: Project) -> list[str]:
    """여행일지 compose가 올리는 사진: EXIF를 지우고 흐린 사진을 촬영 시각순(1..N)으로 둔 것."""
    return [f"clean/{n}.jpg" for n in range(1, len(project.photos) + 1)]


def compose_payload(project: Project) -> dict:
    payload = {"prompt": project.prompt, "photos": [p.name for p in project.photos]}
    if project.kind == ProjectKind.TRAVEL:
        payload |= {"mode": "travel", "travel": {"show_place": project.show_place, "blur": project.blur_enabled}}
    return payload


def diary_compose_payload(project: Project) -> dict:
    style = "travel" if project.kind == ProjectKind.TRAVEL_VIDEO else "vlog"
    return {
        "style": style,
        "prompt": project.prompt,
        "items": [{"name": p.name, "kind": "clip" if p.is_clip else "photo"} for p in project.photos],
        "show_place": project.show_place,
        "blur": project.blur_enabled,
    }


def clean_scene_names(n: int) -> list[str]:
    """diary_compose가 올리는 장면 영상: 흐리고 메타를 지운 장면 1..n(구성표 장면 순서)."""
    return [f"clean/scenes/{k}.mp4" for k in range(1, n + 1)]


def diary_render_payload(project: Project, short: Short | None = None) -> dict:
    """숏폼은 diary-1 하나이고 그 edl이 구성표다. 훅 제목을 고친 재렌더는 고친 숏폼을 넘긴다."""
    if short is None:
        [short] = project.shorts
    return {"storyboard": dict(short.edl), "scenes": clean_scene_names(len(short.edl["scenes"]))}


def promo_render_payload(project: Project, short: Short | None = None) -> dict:
    """사진 프로젝트의 숏폼은 promo-1 하나이고 그 edl이 장면 구성표다. 훅 제목을 고친 재렌더는 고친 숏폼을 넘긴다.

    여행일지는 원본 대신 흐린 clean 사진으로 만들고 AI 음성을 넣지 않는다(재렌더도 같다)."""
    if short is None:
        [short] = project.shorts
    if project.kind == ProjectKind.TRAVEL:
        return {"storyboard": dict(short.edl), "photos": clean_photo_names(project), "voice": False}
    return {"storyboard": dict(short.edl), "photos": [p.name for p in project.photos]}


def to_feedback_dto(feedback: ShortFeedback) -> ShortFeedbackDto:
    """평가 응답과 숏폼 목록이 함께 쓴다."""
    return ShortFeedbackDto(rating=feedback.rating.value, reasons=[r.value for r in feedback.reasons],
                            note=feedback.note, updated_at=feedback.updated_at)
