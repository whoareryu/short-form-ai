"""dto → 응답 형식."""

from apps.admin.adapter.inbound.api.schemas.admin_schemas import (
    AdminMeResponse,
    CustomerDetailResponse,
    CustomerPageResponse,
    InsightsResponse,
    LlmCostRowResponse,
    LlmCostsResponse,
    RevealedEmailResponse,
    WeeklyReportsResponse,
)
from apps.admin.app.dtos.admin_dtos import AdminMe, LlmCostReport
from apps.admin.app.dtos.customer_dtos import CustomerDetail, CustomerPage, RevealedEmail
from apps.admin.app.dtos.insight_dtos import ServiceInsights, WeeklyReports


def to_me_response(me: AdminMe) -> AdminMeResponse:
    return AdminMeResponse(id=me.id, nickname=me.nickname)


def to_llm_costs_response(report: LlmCostReport) -> LlmCostsResponse:
    return LlmCostsResponse(range=report.range, since=report.since, total_usd=report.total_usd,
                            rows=[LlmCostRowResponse(**r.model_dump()) for r in report.rows])


def to_customer_page_response(page: CustomerPage) -> CustomerPageResponse:
    return CustomerPageResponse.model_validate(page.model_dump())


def to_customer_detail_response(detail: CustomerDetail) -> CustomerDetailResponse:
    return CustomerDetailResponse.model_validate(detail.model_dump())


def to_revealed_email_response(revealed: RevealedEmail) -> RevealedEmailResponse:
    return RevealedEmailResponse(email=revealed.email)


def to_insights_response(insights: ServiceInsights) -> InsightsResponse:
    return InsightsResponse.model_validate(insights.model_dump())


def to_weekly_reports_response(reports: WeeklyReports) -> WeeklyReportsResponse:
    return WeeklyReportsResponse.model_validate(reports.model_dump())
