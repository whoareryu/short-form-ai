"""dto → 응답 형식."""

from apps.admin.adapter.inbound.api.schemas.admin_schemas import AdminMeResponse
from apps.admin.app.dtos.admin_dtos import AdminMe


def to_me_response(me: AdminMe) -> AdminMeResponse:
    return AdminMeResponse(id=me.id, nickname=me.nickname)
