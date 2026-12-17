"""dto → 응답 형식."""

from apps.admin.adapter.inbound.api.schemas.admin_schemas import (
    AdminMeResponse,
    CustomerDetailResponse,
    CustomerPageResponse,
    FeedbackReasonCountResponse,
    FeedbackReportResponse,
    FeedbackRowResponse,
    InsightsResponse,
    IpRequestsResponse,
    LlmCostRowResponse,
    LlmCostsResponse,
    RevealedEmailResponse,
    SecurityResponse,
    VisitsResponse,
    WeeklyReportsResponse,
)
from apps.admin.app.dtos.admin_dtos import AdminMe, LlmCostReport
from apps.admin.app.dtos.customer_dtos import CustomerDetail, CustomerPage, RevealedEmail
from apps.admin.app.dtos.feedback_dtos import FeedbackReport
from apps.admin.app.dtos.insight_dtos import ServiceInsights, WeeklyReports
from apps.admin.app.dtos.visit_dtos import IpRequests, SecurityReport, Visits


def to_me_response(me: AdminMe) -> AdminMeResponse:
    return AdminMeResponse(id=me.id, nickname=me.nickname)


def to_llm_costs_response(report: LlmCostReport) -> LlmCostsResponse:
    return LlmCostsResponse(range=report.range, since=report.since, total_usd=report.total_usd,
                            rows=[LlmCostRowResponse(**r.model_dump()) for r in report.rows])


def to_feedback_report_response(report: FeedbackReport) -> FeedbackReportResponse:
    return FeedbackReportResponse(
        range=report.range, since=report.since, consent_only=report.consent_only, total=report.total, good=report.good, bad=report.bad,
        good_ratio=report.good_ratio,
        reasons=[FeedbackReasonCountResponse(reason=r, count=n) for r, n in report.reasons.items()],
        recent=[FeedbackRowResponse(**r.model_dump()) for r in report.recent],
    )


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


def to_visits_response(visits: Visits) -> VisitsResponse:
    return VisitsResponse.model_validate(visits.model_dump())


def to_security_response(report: SecurityReport) -> SecurityResponse:
    return SecurityResponse.model_validate(report.model_dump())


def to_ip_requests_response(requests: IpRequests) -> IpRequestsResponse:
    return IpRequestsResponse.model_validate(requests.model_dump())
