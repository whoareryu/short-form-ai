"""AccountData 포트를 core 회원 삭제 연결점(grid_smith_erasure_manager)으로 구현한다.

core 기록(세션·방문 로그)을 맡는 eraser를 앞에 두고, 앱 조립이 넘긴 BC eraser(editing·admin)를 차례로 부른다.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from apps.identity.app.ports.output.account_data import AccountData
from core.matrix.grid_smith_erasure_manager import AccountDataEraser, CoreRecordsEraser


class CoreAccountData(AccountData):
    def __init__(self, session: Session, erasers: list[AccountDataEraser]) -> None:
        self._session = session
        self._erasers = [CoreRecordsEraser(), *erasers]

    def busy(self, user_id: UUID) -> bool:
        return any(e.busy(self._session, user_id) for e in self._erasers)

    def count(self, user_id: UUID) -> dict[str, int]:
        return {k: v for e in self._erasers for k, v in e.count(self._session, user_id).items()}

    def erase(self, user_id: UUID) -> dict[str, int]:
        return {k: v for e in self._erasers for k, v in e.erase(self._session, user_id).items()}

    def erased(self, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        for e in self._erasers:
            e.erased(self._session, user_id, summary, path, now)
