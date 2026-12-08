"""OAuth 제공자 포트. 구글·카카오가 각각 구현한다."""

from abc import ABC, abstractmethod
from collections.abc import Mapping

from apps.identity.app.dtos.auth_dtos import ProviderProfile
from apps.identity.domain.value_objects.provider import Provider


class OAuthProvider(ABC):
    @abstractmethod
    def authorize_url(self, state: str) -> str:
        """사용자를 보낼 동의 화면 주소."""

    @abstractmethod
    def fetch_profile(self, code: str) -> ProviderProfile:
        """콜백의 code를 토큰으로 바꾸고 사용자 정보를 받는다. 실패하면 OAuthFailed."""


# 설정된 제공자만 담는다(client id·secret이 빈 제공자는 빠진다)
Providers = Mapping[Provider, OAuthProvider]
