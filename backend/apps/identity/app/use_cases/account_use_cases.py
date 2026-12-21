"""회원 삭제 유스케이스 구현."""

from datetime import datetime
from uuid import UUID

from apps.identity.app.dtos.auth_dtos import PruneAccountsDto
from apps.identity.app.ports.input.account_use_cases import DeleteAccount, PruneInactiveAccounts
from apps.identity.app.ports.output.account_data import AccountData
from apps.identity.app.ports.output.clock import Clock
from apps.identity.app.ports.output.user_repository import UserRepository
from apps.identity.domain.errors import AccountBusy, UserNotFound

USER_ROWS = "identity_users"


def _delete(users: UserRepository, data: AccountData, user_id: UUID, path: str, now: datetime) -> dict[str, int]:
    """다른 곳의 데이터를 먼저 지우고 사용자 행을 지운 뒤 감사 기록을 남긴다. 처리 중 작업이 있으면 아무것도 지우지 않는다."""
    if data.busy(user_id):
        raise AccountBusy("처리 중인 영상 작업이 있어요. 작업이 끝난 뒤 다시 시도해 주세요")
    summary = data.erase(user_id)
    users.delete(user_id)
    summary[USER_ROWS] = 1
    data.erased(user_id, summary, path, now)
    return summary


class DeleteAccountService(DeleteAccount):
    def __init__(self, users: UserRepository, data: AccountData, clock: Clock) -> None:
        self._users = users
        self._data = data
        self._clock = clock

    def _require(self, user_id: UUID) -> None:
        if self._users.get(user_id) is None:
            raise UserNotFound("사용자를 찾을 수 없다")

    def plan(self, user_id: UUID) -> dict[str, int]:
        self._require(user_id)
        return {**self._data.count(user_id), USER_ROWS: 1}

    def execute(self, user_id: UUID, path: str) -> dict[str, int]:
        self._require(user_id)
        return _delete(self._users, self._data, user_id, path, self._clock.now())


class PruneInactiveAccountsService(PruneInactiveAccounts):
    def __init__(self, users: UserRepository, data: AccountData, clock: Clock) -> None:
        self._users = users
        self._data = data
        self._clock = clock

    def execute(self, cutoff: datetime, path: str) -> PruneAccountsDto:
        deleted = skipped = 0
        for user_id in self._users.ids_last_login_before(cutoff):
            try:
                _delete(self._users, self._data, user_id, path, self._clock.now())
                deleted += 1
            except AccountBusy:
                skipped += 1
        return PruneAccountsDto(deleted=deleted, skipped=skipped)
