"""dto ↔ schema 변환."""

from apps.identity.adapter.inbound.api.schemas.auth_schemas import MeResponse, TokenLoginResponse
from apps.identity.app.dtos.auth_dtos import TokenLoginDto, UserDto
from apps.identity.dependencies.identity_dependencies import is_admin_email


def to_me_response(dto: UserDto) -> MeResponse:
    return MeResponse(id=dto.id, provider=dto.provider, name=dto.name, nickname=dto.nickname, email=dto.email,
                      is_admin=is_admin_email(dto.email))


def to_token_login_response(dto: TokenLoginDto) -> TokenLoginResponse:
    return TokenLoginResponse(session_token=dto.session_token, expires_at=dto.expires_at,
                              user=to_me_response(dto.user))
