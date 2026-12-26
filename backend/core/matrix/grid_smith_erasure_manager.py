"""회원 삭제(탈퇴·삭제 요구·장기 미접속 파기) 때 BC마다 자기 데이터를 지우는 연결점.

identity가 사용자를 지우며 부르고, 다른 BC(editing·admin)는 `AccountDataEraser`를 구현해 앱 조립(main.py·스크립트)이
`app.state.account_erasers`나 인자로 넘긴다. BC끼리 import하지 않으려고 core에 둔다.
로그인 세션(auth_sessions)과 방문 로그(access_logs)는 core 테이블이라 `CoreRecordsEraser`가 맡는다.
모든 메서드는 부르는 쪽 트랜잭션(db)에서 돈다. commit은 부르는 쪽이 한다.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from fastapi import Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from core.matrix.grid_operator_access_log_manager import AccessLogOrm
from core.matrix.grid_zion_session_manager import AuthSessionOrm

ERASERS_STATE = "account_erasers"


class AccountDataEraser(ABC):
    @abstractmethod
    def busy(self, db: Session, user_id: UUID) -> bool:
        """지금 지우면 안 되는 일(처리 중 작업)이 있는가."""

    @abstractmethod
    def count(self, db: Session, user_id: UUID) -> dict[str, int]:
        """지우거나 끊을 행·객체 수(이름 → 수). 지우기 전 목록 보기용."""

    @abstractmethod
    def erase(self, db: Session, user_id: UUID) -> dict[str, int]:
        """지우고 지운 수를 `count`와 같은 이름으로 돌려준다."""

    def erased(self, db: Session, user_id: UUID, summary: dict[str, int], path: str, now: datetime) -> None:
        """사용자 행까지 지운 뒤 한 번 불린다. summary는 모든 eraser의 결과를 합친 것. 기본은 아무것도 하지 않는다."""
        return None


class CoreRecordsEraser(AccountDataEraser):
    """로그인 세션은 지우고, 방문 로그는 보존 기록이라 행은 두고 user_id만 NULL로 끊는다."""

    def busy(self, db: Session, user_id: UUID) -> bool:
        return False

    def count(self, db: Session, user_id: UUID) -> dict[str, int]:
        def n(orm: type, where) -> int:
            return db.scalar(select(func.count()).select_from(orm).where(where)) or 0
        return {"auth_sessions": n(AuthSessionOrm, AuthSessionOrm.user_id == user_id),
                "access_logs_unlinked": n(AccessLogOrm, AccessLogOrm.user_id == user_id)}

    def erase(self, db: Session, user_id: UUID) -> dict[str, int]:
        sessions = db.execute(delete(AuthSessionOrm).where(AuthSessionOrm.user_id == user_id)).rowcount
        logs = db.execute(update(AccessLogOrm).where(AccessLogOrm.user_id == user_id).values(user_id=None)).rowcount
        return {"auth_sessions": sessions, "access_logs_unlinked": logs}


def get_account_erasers(request: Request) -> list[AccountDataEraser]:
    """main.create_app이 app.state에 둔 BC eraser들. core 기록용 eraser는 identity 어댑터가 앞에 붙인다."""
    return list(getattr(request.app.state, ERASERS_STATE, []))
