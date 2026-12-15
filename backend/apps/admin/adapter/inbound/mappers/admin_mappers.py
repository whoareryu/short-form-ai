"""dto → 응답 형식."""

from apps.admin.adapter.inbound.api.schemas.admin_schemas import AdminMeResponse, LlmCostRowResponse, LlmCostsResponse
from apps.admin.app.dtos.admin_dtos import AdminMe, LlmCostReport


def to_me_response(me: AdminMe) -> AdminMeResponse:
    return AdminMeResponse(id=me.id, nickname=me.nickname)


def to_llm_costs_response(report: LlmCostReport) -> LlmCostsResponse:
    return LlmCostsResponse(range=report.range, since=report.since, total_usd=report.total_usd,
                            rows=[LlmCostRowResponse(**r.model_dump()) for r in report.rows])
