"""회원 삭제 유스케이스 입력 포트. 탈퇴 API, 삭제 요구 스크립트, 장기 미접속 파기가 같은 삭제를 쓴다."""

from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from apps.identity.app.dtos.auth_dtos import PruneAccountsDto


class DeleteAccount(ABC):
    @abstractmethod
    def plan(self, user_id: UUID) -> dict[str, int]:
        """지우거나 끊을 행·객체 수. 사용자가 없으면 UserNotFound."""

    @abstractmethod
    def execute(self, user_id: UUID, path: str) -> dict[str, int]:
        """처리 중 작업이 있으면 AccountBusy. path는 감사 기록에 남길 호출 경로."""


class PruneInactiveAccounts(ABC):
    @abstractmethod
    def execute(self, cutoff: datetime, path: str) -> PruneAccountsDto:
        """마지막 로그인이 cutoff보다 이른 계정을 지운다. 처리 중 작업이 있는 계정은 건너뛴다."""
