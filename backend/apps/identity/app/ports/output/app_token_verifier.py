"""앱 토큰 검증 포트. 앱이 네이티브 SDK로 받은 제공자 토큰을 확인한다."""

from abc import ABC, abstractmethod
from collections.abc import Mapping

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.domain.value_objects.provider import Provider


class AppTokenVerifier(ABC):
    @abstractmethod
    def verify(self, token: str) -> ProviderProfile:
        """우리 앱이 받은 유효한 토큰이면 사용자 정보. 아니면 InvalidProviderToken, 통신 실패는 OAuthFailed."""


# 앱 설정이 있는 제공자만 담는다
TokenVerifiers = Mapping[Provider, AppTokenVerifier]
