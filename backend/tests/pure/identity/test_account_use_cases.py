"""회원 삭제 유스케이스. 다른 곳의 데이터(AccountData)는 대역으로 둔다."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from apps.identity.app.ports.output.account_data import AccountData
from apps.identity.app.use_cases.account_use_cases import DeleteAccountService, PruneInactiveAccountsService
from apps.identity.domain.entities.user import User
from apps.identity.domain.errors import AccountBusy, UserNotFound
from apps.identity.domain.value_objects.provider import Provider
from tests.pure.identity.fakes import FixedClock, InMemoryUserRepository

NOW = datetime(2027, 3, 31, tzinfo=UTC)


class FakeAccountData(AccountData):
    def __init__(self, busy: set[UUID] | None = None) -> None:
        self.busy_ids = busy or set()
        self.erased_ids: list[UUID] = []
        self.records: list[tuple[UUID, dict[str, int], str]] = []

    def busy(self, user_id: UUID) -> bool:
        return user_id in self.busy_ids

    def count(self, user_id: UUID) -> dict[str, int]:
        return {"editing_projects": 2}

    def erase(self, user_id: UUID) -> dict[str, int]:
        self.erased_ids.append(user_id)
        return {"editing_projects": 2}

    def erased(self, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        self.records.append((user_id, summary, path))


def _user(users: InMemoryUserRepository, last_login: datetime) -> UUID:
    user = User.create(user_id=uuid4(), provider=Provider.GOOGLE, provider_subject=str(uuid4()),
                       email=None, name=None, now=last_login)
    users.add(user)
    return user.id


def test_delete_erases_data_then_user_then_records():
    users, data = InMemoryUserRepository(), FakeAccountData()
    uid = _user(users, NOW)
    service = DeleteAccountService(users, data, FixedClock(NOW))
    assert service.plan(uid) == {"editing_projects": 2, "identity_users": 1}
    assert service.execute(uid, "/api/v1/auth/me") == {"editing_projects": 2, "identity_users": 1}
    assert users.get(uid) is None
    assert data.records == [(uid, {"editing_projects": 2, "identity_users": 1}, "/api/v1/auth/me")]


def test_busy_account_is_not_touched():
    users = InMemoryUserRepository()
    uid = _user(users, NOW)
    data = FakeAccountData(busy={uid})
    with pytest.raises(AccountBusy):
        DeleteAccountService(users, data, FixedClock(NOW)).execute(uid, "/x")
    assert users.get(uid) is not None and data.erased_ids == [] and data.records == []


def test_unknown_user():
    with pytest.raises(UserNotFound):
        DeleteAccountService(InMemoryUserRepository(), FakeAccountData(), FixedClock(NOW)).execute(uuid4(), "/x")


def test_prune_deletes_only_inactive_and_skips_busy():
    users = InMemoryUserRepository()
    old = _user(users, NOW - timedelta(days=400))
    busy = _user(users, NOW - timedelta(days=400))
    recent = _user(users, NOW - timedelta(days=10))
    data = FakeAccountData(busy={busy})
    result = PruneInactiveAccountsService(users, data, FixedClock(NOW)).execute(NOW - timedelta(days=365), "p")
    assert (result.deleted, result.skipped) == (1, 1)
    assert users.get(old) is None and users.get(busy) is not None and users.get(recent) is not None
