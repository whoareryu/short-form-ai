"""숏폼 평가·다운로드 기록 유스케이스 구현. 프로젝트 소유자만 쓸 수 있다(남의 프로젝트는 없음으로 답한다)."""

from uuid import UUID

from apps.editing.app.dtos.feedback_dtos import ShortFeedbackDto, SubmitShortFeedbackCommand
from apps.editing.app.ports.input.feedback_use_cases import (
    DeleteShortFeedback,
    RecordShortDownload,
    SubmitShortFeedback,
)
from apps.editing.app.ports.output.clock import Clock
from apps.editing.app.ports.output.project_repository import ProjectRepository
from apps.editing.app.ports.output.short_download_log import ShortDownloadLog
from apps.editing.app.ports.output.short_feedback_repository import ShortFeedbackRepository
from apps.editing.app.use_cases._shared import load_project, to_feedback_dto
from apps.editing.domain.entities.short_feedback import ShortFeedback


class SubmitShortFeedbackService(SubmitShortFeedback):
    """결과 영상이 있는 숏폼(done, 재렌더 중)에만 받는다. 다시 보내면 덮어쓴다."""

    def __init__(self, projects: ProjectRepository, feedbacks: ShortFeedbackRepository, clock: Clock) -> None:
        self._projects = projects
        self._feedbacks = feedbacks
        self._clock = clock

    def execute(self, cmd: SubmitShortFeedbackCommand) -> ShortFeedbackDto:
        project = load_project(self._projects, cmd.project_id, owner_id=cmd.owner_id)
        short = project.finished_short(cmd.short_id)
        assert short.output_name is not None  # finished_short가 보장한다
        values = dict(rating=cmd.rating, reasons=cmd.reasons, note=cmd.note, output_name=short.output_name,
                      rendered_at=short.rendered_at, now=self._clock.now())
        existing = self._feedbacks.get(project.id, short.short_id)
        if existing is None:
            feedback = ShortFeedback.submit(project_id=project.id, short_id=short.short_id, **values)
        else:
            feedback = existing.revise(**values)
        self._feedbacks.save(feedback)
        return to_feedback_dto(feedback)


class DeleteShortFeedbackService(DeleteShortFeedback):
    """상태와 상관없이 지울 수 있고, 없으면 그대로 성공한다."""

    def __init__(self, projects: ProjectRepository, feedbacks: ShortFeedbackRepository) -> None:
        self._projects = projects
        self._feedbacks = feedbacks

    def execute(self, project_id: UUID, short_id: str, owner_id: UUID) -> None:
        load_project(self._projects, project_id, owner_id=owner_id)
        self._feedbacks.delete(project_id, short_id)


class RecordShortDownloadService(RecordShortDownload):
    """사용자가 다운로드를 누를 때 화면이 알린다. 결과 영상이 있는 숏폼만 센다."""

    def __init__(self, projects: ProjectRepository, downloads: ShortDownloadLog, clock: Clock) -> None:
        self._projects = projects
        self._downloads = downloads
        self._clock = clock

    def execute(self, project_id: UUID, short_id: str, owner_id: UUID) -> None:
        project = load_project(self._projects, project_id, owner_id=owner_id)
        short = project.finished_short(short_id)
        self._downloads.record(project.id, short.short_id, self._clock.now())
