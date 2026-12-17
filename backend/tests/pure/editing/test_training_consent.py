"""AI 개선(평가 세트·학습) 동의. 기본은 꺼짐이고 업로드할 때 켜거나 나중에 끌 수 있다(결정 2026-12-17)."""

from datetime import timedelta
from uuid import uuid4

import pytest

from apps.editing.app.dtos.project_dtos import CreateProjectCommand, SetTrainingConsentCommand
from apps.editing.app.use_cases.project_use_cases import CreateProjectService, SetTrainingConsentService
from apps.editing.domain.errors import ProjectNotFound
from apps.editing.domain.value_objects.statuses import ProjectStatus
from tests.pure.editing.fakes import OWNER, SETTINGS, FakeObjectStorage, FixedClock, InMemoryProjectRepository
from tests.pure.editing.test_project_entity import T0, T1, at, new_project


def test_consent_is_off_by_default():
    p = new_project()
    assert p.training_consent is False and p.training_consent_at is None
    assert p.training_consent_withdrawn_at is None


def test_consent_given_at_creation_records_time():
    p = new_project(training_consent=True)
    assert p.training_consent is True and p.training_consent_at == T0


def test_withdraw_and_give_again():
    p = new_project(training_consent=True)
    assert p.set_training_consent(False, T1) is True
    # 철회해도 마지막으로 동의한 시각은 남기고, 철회 시각을 따로 남긴다
    assert p.training_consent is False and p.training_consent_at == T0 and p.updated_at == T1
    assert p.training_consent_withdrawn_at == T1
    later = T1 + timedelta(minutes=1)
    assert p.set_training_consent(True, later) is True
    assert p.training_consent_at == later and p.training_consent_withdrawn_at is None


def test_same_consent_again_changes_nothing():
    p = new_project(training_consent=True)
    assert p.set_training_consent(True, T1) is False
    assert p.training_consent_at == T0 and p.updated_at == T0


@pytest.mark.parametrize("status", [ProjectStatus.ANALYZING, ProjectStatus.DONE])
def test_consent_can_change_in_any_status(status):
    p = at(status)
    assert p.set_training_consent(True, T1) is True


class Env:
    def __init__(self) -> None:
        self.projects = InMemoryProjectRepository()
        self.storage = FakeObjectStorage()
        self.clock = FixedClock(T0)

    def create(self, **kw):
        cmd = CreateProjectCommand(owner_id=OWNER, filename="a.mp4", content_type="video/mp4", size_bytes=100, **kw)
        return CreateProjectService(self.projects, self.storage, self.clock, SETTINGS).execute(cmd).project

    def set(self, project_id, consent, owner=OWNER):
        cmd = SetTrainingConsentCommand(project_id=project_id, owner_id=owner, consent=consent)
        return SetTrainingConsentService(self.projects, self.storage, self.clock, SETTINGS).execute(cmd)


def test_create_project_without_consent_field_is_off():
    dto = Env().create()
    assert dto.training_consent is False and dto.training_consent_at is None


def test_create_project_with_consent():
    env = Env()
    dto = env.create(training_consent=True)
    assert dto.training_consent is True and dto.training_consent_at == T0
    assert env.projects.get(dto.id).training_consent is True


def test_set_training_consent_saves():
    env = Env()
    pid = env.create(training_consent=True).id
    env.clock.advance(5)
    dto = env.set(pid, False)
    assert dto.training_consent is False and dto.training_consent_at == T0
    assert dto.training_consent_withdrawn_at == T0 + timedelta(seconds=5)
    assert env.projects.get(pid).training_consent is False


def test_set_training_consent_of_other_owner_is_not_found():
    env = Env()
    pid = env.create().id
    with pytest.raises(ProjectNotFound):
        env.set(pid, True, owner=uuid4())
