"""리소스 dto → 응답 형식."""

from apps.admin.adapter.inbound.api.schemas.resource_schemas import ResourcesResponse
from apps.admin.app.dtos.resource_dtos import ResourcesReport


def to_resources_response(report: ResourcesReport) -> ResourcesResponse:
    return ResourcesResponse.model_validate(report.model_dump())
