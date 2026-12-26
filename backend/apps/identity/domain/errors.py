"""identity BC 도메인 오류."""


class IdentityError(Exception):
    """identity BC 오류의 기반."""


class UnknownProvider(IdentityError):
    pass


class ProviderNotConfigured(IdentityError):
    """제공자 client id·secret이 설정되지 않았다."""


class OAuthFailed(IdentityError):
    """제공자와 토큰·사용자 정보를 주고받지 못했다."""


class InvalidProviderToken(IdentityError):
    """앱이 보낸 제공자 토큰이 무효·만료이거나 우리 앱 것이 아니다."""


class AccessRestricted(IdentityError):
    """허용 목록에 없거나 이메일이 없는 계정이다(개발 중 접근 제한).

    `email`은 제공자가 준 이메일(없으면 None). 방문 로그가 해시와 가린 값으로만 남긴다.
    """

    def __init__(self, message: str, email: str | None = None) -> None:
        super().__init__(message)
        self.email = email


class UserNotFound(IdentityError):
    pass


class InvalidNickname(IdentityError):
    pass


class NicknameTaken(IdentityError):
    """다른 사용자가 이미 쓰는 닉네임이다."""


class AccountBusy(IdentityError):
    """처리 중인 영상 작업이 있어 지금은 계정을 지울 수 없다. 작업이 끝난 뒤 다시 시도한다."""


class UserAlreadyExists(IdentityError):
    """같은 제공자 계정(provider, subject)의 사용자가 이미 있다. 첫 로그인이 동시에 들어오면 난다."""
