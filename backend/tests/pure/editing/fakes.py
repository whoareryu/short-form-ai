"""시스템 경계 포트의 가짜 구현."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from apps.editing.app.dtos.settings import EditingSettings
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.job_repository import JobRepository
from apps.editing.app.ports.output.multipart_upload_storage import MultipartUploadStorage
from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.app.ports.output.short_download_log import ShortDownloadLog
from apps.editing.app.ports.output.short_feedback_repository import ShortFeedbackRepository
from apps.editing.domain.entities.job import Job
from apps.editing.domain.entities.project import Project
from apps.editing.domain.entities.short_feedback import ShortFeedback
from apps.editing.domain.value_objects.statuses import WORKING_STATUSES, JobKind, JobStatus

OWNER = UUID("00000000-0000-4000-8000-000000000001")  # 테스트 프로젝트의 소유자

SETTINGS = EditingSettings(
    max_upload_bytes=1000, presign_expires_seconds=600, job_lease_seconds=60, job_max_attempts=2,
    upload_part_bytes=300,
)


class InMemoryProjectRepository(ProjectRepository):
    def __init__(self) -> None:
        self.items: dict[UUID, Project] = {}
        self.locked: set[UUID] = set()  # for_update=True로 읽은 id
        self.locked_owners: list[UUID] = []  # lock_owner로 잠근 사용자 id

    def add(self, project: Project) -> None:
        self.items[project.id] = project

    def get(self, project_id: UUID, *, for_update: bool = False) -> Project | None:
        if for_update:
            self.locked.add(project_id)
        return self.items.get(project_id)

    def save(self, project: Project) -> None:
        self.items[project.id] = project

    def lock_owner(self, owner_id: UUID) -> None:
        self.locked_owners.append(owner_id)

    def count_active(self) -> int:
        return sum(1 for p in self.items.values() if p.status in WORKING_STATUSES)

    def count_active_by_owner(self, owner_id: UUID) -> int:
        return sum(1 for p in self.items.values() if p.owner_id == owner_id and p.status in WORKING_STATUSES)

    def count_created_by_owner_since(self, owner_id: UUID, since: datetime) -> int:
        return sum(1 for p in self.items.values() if p.owner_id == owner_id and p.created_at >= since)

    def list_by_owner(self, owner_id: UUID, *, limit: int, offset: int) -> list[Project]:
        mine = sorted((p for p in self.items.values() if p.owner_id == owner_id),
                      key=lambda p: (p.created_at, p.id), reverse=True)
        return mine[offset:offset + limit]


class InMemoryJobRepository(JobRepository):
    def __init__(self) -> None:
        self.items: dict[UUID, Job] = {}
        self.locked: set[UUID] = set()  # for_update=True로 읽은 id

    def add(self, job: Job) -> None:
        self.items[job.id] = job

    def get(self, job_id: UUID, *, for_update: bool = False) -> Job | None:
        if for_update:
            self.locked.add(job_id)
        return self.items.get(job_id)

    def save(self, job: Job) -> None:
        self.items[job.id] = job

    def next_claimable(self, now: datetime, kinds: Sequence[JobKind] | None) -> Job | None:
        candidates = [
            j for j in self.items.values()
            if j.can_be_claimed(now) and (kinds is None or j.kind in kinds)
        ]
        return min(candidates, key=lambda j: (j.available_at, j.created_at), default=None)

    def expired_exhausted(self, now: datetime) -> list[Job]:
        return [j for j in self.items.values() if j.is_expired_and_exhausted(now)]

    def queue_timed_out(self, now: datetime, timeout_seconds: int) -> list[Job]:
        return [j for j in self.items.values() if j.is_queue_timed_out(now, timeout_seconds)]

    def queue_timed_out_for_project(self, project_id: UUID, now: datetime, timeout_seconds: int) -> Job | None:
        found = [j for j in self.for_project(project_id) if j.is_queue_timed_out(now, timeout_seconds)]
        if not found:
            return None
        self.locked.add(found[-1].id)
        return found[-1]

    def last_claimed_at(self) -> datetime | None:
        return max((j.claimed_at for j in self.items.values() if j.claimed_at is not None), default=None)

    def has_live_lease(self, now: datetime) -> bool:
        return any(j.status == JobStatus.RUNNING and j.lease_expires_at is not None and j.lease_expires_at > now
                   for j in self.items.values())

    def latest_for_project(self, project_id: UUID, kind: JobKind) -> Job | None:
        jobs = [j for j in self.for_project(project_id) if j.kind == kind]
        return jobs[-1] if jobs else None

    def expired_exhausted_for_project(self, project_id: UUID, now: datetime) -> Job | None:
        running = [j for j in self.for_project(project_id) if j.status == JobStatus.RUNNING]
        if not running or not running[-1].is_expired_and_exhausted(now):
            return None
        self.locked.add(running[-1].id)
        return running[-1]

    def for_project(self, project_id: UUID) -> list[Job]:
        """테스트 확인용: 생성 순서대로."""
        return sorted((j for j in self.items.values() if j.project_id == project_id),
                      key=lambda j: j.created_at)


class FakeObjectStorage(ObjectStorage):
    def __init__(self) -> None:
        self.sizes: dict[str, int] = {}
        self.put_content_types: dict[str, str | None] = {}
        self.put_content_lengths: dict[str, int | None] = {}
        self.get_filenames: dict[str, str | None] = {}  # presign_get에 넘긴 download_filename
        self.put_expires: dict[str, int] = {}  # presign_put에 넘긴 만료(초)
        self.get_expires: dict[str, int] = {}  # presign_get에 넘긴 만료(초)

    def presign_put(self, key: str, *, content_type: str | None, content_length: int | None,
                    expires_seconds: int) -> str:
        self.put_content_types[key] = content_type
        self.put_content_lengths[key] = content_length
        self.put_expires[key] = expires_seconds
        return f"https://fake/put/{key}"

    def presign_get(self, key: str, *, expires_seconds: int, download_filename: str | None = None) -> str:
        self.get_filenames[key] = download_filename
        self.get_expires[key] = expires_seconds
        return f"https://fake/get/{key}"

    def head(self, key: str) -> int | None:
        return self.sizes.get(key)


class FakeMultipartStorage(FakeObjectStorage, MultipartUploadStorage):
    """나눠 올리기도 흉내 낸다. 완료하면 서명한 파트 길이의 합을 객체 크기로 둔다."""

    def __init__(self) -> None:
        super().__init__()
        self.uploads: dict[str, tuple[str, str]] = {}  # upload_id -> (key, content_type)
        self.part_lengths: dict[tuple[str, int], int] = {}  # (upload_id, 파트 번호) -> 서명에 묶은 길이
        self.part_expires: dict[tuple[str, int], int] = {}
        self.completed: list[tuple[str, str, list[tuple[int, str]]]] = []
        self.aborted: list[tuple[str, str]] = []

    def start_multipart(self, key: str, *, content_type: str) -> str:
        upload_id = f"up{len(self.uploads) + 1}"
        self.uploads[upload_id] = (key, content_type)
        return upload_id

    def presign_upload_part(self, key: str, upload_id: str, part_number: int, *, content_length: int,
                            expires_seconds: int) -> str:
        self.part_lengths[(upload_id, part_number)] = content_length
        self.part_expires[(upload_id, part_number)] = expires_seconds
        return f"https://fake/part/{key}?upload={upload_id}&part={part_number}"

    def complete_multipart(self, key: str, upload_id: str, parts: list[tuple[int, str]]) -> None:
        if self.uploads.get(upload_id, (None,))[0] != key:
            return  # 이미 끝났거나 취소한 업로드
        self.completed.append((key, upload_id, parts))
        self.sizes[key] = sum(self.part_lengths[(upload_id, n)] for n, _ in parts)
        del self.uploads[upload_id]

    def abort_multipart(self, key: str, upload_id: str) -> None:
        self.aborted.append((key, upload_id))
        self.uploads.pop(upload_id, None)


class FixedClock(Clock):
    def __init__(self, now: datetime) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


class InMemoryShortFeedbackRepository(ShortFeedbackRepository):
    def __init__(self) -> None:
        self.items: dict[tuple[UUID, str], ShortFeedback] = {}

    def get(self, project_id: UUID, short_id: str) -> ShortFeedback | None:
        return self.items.get((project_id, short_id))

    def save(self, feedback: ShortFeedback) -> None:
        self.items[(feedback.project_id, feedback.short_id)] = feedback

    def delete(self, project_id: UUID, short_id: str) -> None:
        self.items.pop((project_id, short_id), None)

    def list_for_project(self, project_id: UUID) -> list[ShortFeedback]:
        return [f for (pid, _), f in self.items.items() if pid == project_id]


class InMemoryShortDownloadLog(ShortDownloadLog):
    def __init__(self) -> None:
        self.records: dict[tuple[UUID, str], list[datetime]] = {}  # 누른 시각들

    def record(self, project_id: UUID, short_id: str, now: datetime) -> None:
        self.records.setdefault((project_id, short_id), []).append(now)
