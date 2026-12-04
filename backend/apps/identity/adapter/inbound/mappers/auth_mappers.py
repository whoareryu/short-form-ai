"""dto ↔ schema 변환."""

from apps.identity.adapter.inbound.api.schemas.auth_schemas import MeResponse
from apps.identity.app.dtos.auth_dtos import UserDto


def to_me_response(dto: UserDto) -> MeResponse:
    return MeResponse(id=dto.id, provider=dto.provider, name=dto.name, nickname=dto.nickname, email=dto.email)
