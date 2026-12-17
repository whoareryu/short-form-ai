"""숏폼 평가·다운로드 기록 유스케이스 테스트."""

from datetime import timedelta
from uuid import uuid4

import pytest

from apps.editing.app.dtos.feedback_dtos import SubmitShortFeedbackCommand
from apps.editing.app.use_cases.feedback_use_cases import (
    DeleteShortFeedbackService,
    RecordShortDownloadService,
    SubmitShortFeedbackService,
)
from apps.editing.app.use_cases.project_use_cases import ListShortsService
from apps.editing.domain.errors import InvalidStateTransition, InvalidValue, ProjectNotFound, UnknownShort
from apps.editing.domain.value_objects.feedback import FeedbackRating, FeedbackReason
from apps.editing.domain.value_objects.statuses import ProjectStatus
from tests.pure.editing.fakes import (
    SETTINGS,
    FakeObjectStorage,
    FixedClock,
    InMemoryProjectRepository,
    InMemoryShortDownloadLog,
    InMemoryShortFeedbackRepository,
)
from tests.pure.editing.test_project_entity import T1, at


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.feedbacks = InMemoryShortFeedbackRepository()
        self.downloads = InMemoryShortDownloadLog()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T1 + timedelta(hours=1))

    def project(self, status=ProjectStatus.DONE):
        p = at(status)
        self.projects.add(p)
        return p

    def submit(self, project, short_id="sh1", rating=FeedbackRating.BAD, reasons=(FeedbackReason.BAD_CUT,),
               note=None, owner_id=None):
        cmd = SubmitShortFeedbackCommand(project_id=project.id, owner_id=owner_id or project.owner_id,
                                         short_id=short_id, rating=rating, reasons=list(reasons), note=note)
        return SubmitShortFeedbackService(self.projects, self.feedbacks, self.clock).execute(cmd)

    def delete(self, project, short_id="sh1", owner_id=None):
        DeleteShortFeedbackService(self.projects, self.feedbacks).execute(
            project.id, short_id, owner_id or project.owner_id)

    def download(self, project, short_id="sh1", owner_id=None):
        RecordShortDownloadService(self.projects, self.downloads, self.clock).execute(
            project.id, short_id, owner_id or project.owner_id)

    def shorts(self, project):
        return ListShortsService(self.projects, self.feedbacks, self.storage, SETTINGS).execute(
            project.id, project.owner_id)


@pytest.fixture
def env() -> Env:
    return Env()


def test_submit_saves_feedback_with_render_identity(env):
    p = env.project()
    dto = env.submit(p, note=" 컷이 튀어요 ")
    assert (dto.rating, dto.reasons, dto.note, dto.updated_at) == ("bad", ["bad_cut"], "컷이 튀어요", env.clock.now())
    saved = env.feedbacks.get(p.id, "sh1")
    assert saved.output_name == "out/1.mp4" and saved.rendered_at == T1  # 어느 렌더에 대한 평가인지


def test_submit_again_overwrites(env):
    p = env.project()
    env.submit(p)
    first_at = env.clock.now()
    env.clock.advance(60)
    dto = env.submit(p, rating=FeedbackRating.GOOD, reasons=())
    assert dto.rating == "good" and dto.reasons == []
    saved = env.feedbacks.get(p.id, "sh1")
    assert saved.created_at == first_at and saved.updated_at == env.clock.now()
    assert len(env.feedbacks.items) == 1


def test_submit_while_rerendering_keeps_old_render_identity(env):
    p = env.project()
    p.edit_hook_title("sh1", "새 제목", T1)
    env.submit(p)
    assert env.feedbacks.get(p.id, "sh1").rendered_at == T1


def test_submit_errors(env):
    p = env.project()
    with pytest.raises(UnknownShort):
        env.submit(p, short_id="zz")
    with pytest.raises(ProjectNotFound):
        env.submit(p, owner_id=uuid4())
    with pytest.raises(InvalidValue):
        env.submit(p, rating=FeedbackRating.GOOD, reasons=(FeedbackReason.OTHER,))
    with pytest.raises(InvalidStateTransition):
        env.submit(env.project(ProjectStatus.RENDERING))  # 처음 렌더 중
    assert env.feedbacks.items == {}


def test_delete_removes_feedback_and_is_idempotent(env):
    p = env.project()
    env.submit(p)
    env.delete(p)
    assert env.feedbacks.get(p.id, "sh1") is None
    env.delete(p)  # 없어도 성공
    with pytest.raises(ProjectNotFound):
        env.delete(p, owner_id=uuid4())


def test_list_shorts_includes_my_feedback(env):
    p = env.project()
    env.submit(p, short_id="sh0", rating=FeedbackRating.GOOD, reasons=())
    shorts = env.shorts(p)
    assert shorts[0].feedback.rating == "good" and shorts[1].feedback is None


def test_record_download(env):
    p = env.project()
    env.download(p)
    env.clock.advance(5)
    env.download(p)
    assert len(env.downloads.records[(p.id, "sh1")]) == 2
    with pytest.raises(UnknownShort):
        env.download(p, short_id="zz")
    with pytest.raises(ProjectNotFound):
        env.download(p, owner_id=uuid4())
    with pytest.raises(InvalidStateTransition):
        env.download(env.project(ProjectStatus.RENDERING))
