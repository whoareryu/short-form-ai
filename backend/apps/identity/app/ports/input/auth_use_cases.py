"""로그인 유스케이스 입력 포트."""

from abc import ABC, abstractmethod
from uuid import UUID

from apps.identity.app.dtos.auth_dtos import TokenLoginDto, UserDto


class StartLogin(ABC):
    @abstractmethod
    def execute(self, provider: str, state: str, code_verifier: str) -> str:
        """제공자 동의 화면 주소."""


class CompleteLogin(ABC):
    @abstractmethod
    def execute(self, provider: str, code: str, code_verifier: str) -> str:
        """사용자를 찾거나 만들고 세션 토큰을 돌려준다."""


class TokenLogin(ABC):
    @abstractmethod
    def execute(self, provider: str, token: str) -> TokenLoginDto:
        """앱이 받은 제공자 토큰을 확인하고 사용자를 찾거나 만들어 세션을 준다."""


class GetMe(ABC):
    @abstractmethod
    def execute(self, user_id: UUID) -> UserDto: ...


class SetNickname(ABC):
    @abstractmethod
    def execute(self, user_id: UUID, nickname: str) -> UserDto: ...


class Logout(ABC):
    @abstractmethod
    def execute(self, token: str) -> None: ...
