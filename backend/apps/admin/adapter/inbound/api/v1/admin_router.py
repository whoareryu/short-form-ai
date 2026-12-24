"""관리자 API 라우터. 모든 경로가 라우터 단위로 관리자 판정을 거친다(라우트마다 걸면 하나를 빼먹을 수 있다)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response

from apps.admin.adapter.inbound.api.schemas.admin_schemas import (
    AdminMeResponse,
    AdminValidationErrorResponse,
    CustomerDetailResponse,
    CustomerPageResponse,
    ErrorBody,
    FeedbackReportResponse,
    InsightRange,
    InsightsResponse,
    IpRequestsResponse,
    LlmCostsResponse,
    RevealedEmailResponse,
    RevealEmailRequest,
    SecurityResponse,
    VisitsResponse,
    WeeklyReportsResponse,
)
from apps.admin.adapter.inbound.api.schemas.resource_schemas import ResourcesResponse
from apps.admin.adapter.inbound.mappers.admin_mappers import (
    to_customer_detail_response,
    to_customer_page_response,
    to_feedback_report_response,
    to_insights_response,
    to_ip_requests_response,
    to_llm_costs_response,
    to_me_response,
    to_revealed_email_response,
    to_security_response,
    to_visits_response,
    to_weekly_reports_response,
)
from apps.admin.adapter.inbound.mappers.resource_mappers import to_resources_response
from apps.admin.app.dtos.customer_dtos import RevealEmail
from apps.admin.app.ports.input.admin_use_cases import GetAdminMe, GetLlmCosts
from apps.admin.app.ports.input.customer_use_cases import GetCustomer, ListCustomers, RevealCustomerEmail
from apps.admin.app.ports.input.feedback_use_cases import GetFeedbackReport
from apps.admin.app.ports.input.insight_use_cases import GetServiceInsights, GetWeeklyReports
from apps.admin.app.ports.input.resource_use_cases import GetResources
from apps.admin.app.ports.input.visit_use_cases import GetIpRequests, GetSecurityReport, GetVisits
from apps.admin.dependencies.admin_dependencies import (
    CurrentAdminIdDep,
    current_admin_id,
    get_get_admin_me,
    get_feedback_report,
    get_get_customer,
    get_get_llm_costs,
    get_get_resources,
    get_ip_requests,
    get_list_customers,
    get_reveal_customer_email,
    get_security_report,
    get_service_insights,
    get_visits,
    get_weekly_reports,
)
from apps.admin.domain.errors import CustomerNotFound, InvalidCursor

ADMIN_PREFIX = "/api/v1/admin"
# 이메일 원문 보기를 감사 미들웨어에 알리는 request.state 이름(대상 사용자, 사유)
REVEAL_TARGET = "admin_reveal_target"
REVEAL_REASON = "admin_reveal_reason"

router = APIRouter(
    prefix=ADMIN_PREFIX, tags=["admin"], dependencies=[Depends(current_admin_id)],
    responses={
        401: {"model": ErrorBody, "description": "로그인 필요"},
        403: {"model": ErrorBody, "description": "관리자가 아님(admin_only) 또는 허용 목록 밖(access_restricted)"},
        422: {"model": AdminValidationErrorResponse, "description": "요청 검증 실패(경로 UUID·ip_hash, 커서, 기간, hours 1~168, 사유 1~100자)"},
    },
)
_NOT_FOUND: dict = {404: {"model": ErrorBody, "description": "사용자가 없음"}}


@router.get("/me", response_model=AdminMeResponse)
def me(user_id: CurrentAdminIdDep, use_case: Annotated[GetAdminMe, Depends(get_get_admin_me)]) -> AdminMeResponse:
    """화면이 관리자인지 확인한다."""
    return to_me_response(use_case.execute(user_id))


@router.get("/users", response_model=CustomerPageResponse)
def list_users(
    use_case: Annotated[ListCustomers, Depends(get_list_customers)], cursor: str | None = None,
) -> CustomerPageResponse:
    """가입자 목록. 최근 활동 내림차순 50명씩. 이메일은 가린 값만."""
    try:
        return to_customer_page_response(use_case.execute(cursor))
    except InvalidCursor as e:
        raise HTTPException(422, str(e)) from e


@router.get("/users/{user_id}", response_model=CustomerDetailResponse, responses=_NOT_FOUND)
def get_user(user_id: UUID, use_case: Annotated[GetCustomer, Depends(get_get_customer)]) -> CustomerDetailResponse:
    """한 사용자의 집계와 프로젝트 목록(상태만, 파일 이름·자막·요청문 없음)."""
    try:
        return to_customer_detail_response(use_case.execute(user_id))
    except CustomerNotFound as e:
        raise HTTPException(404, str(e)) from e


@router.post("/users/{user_id}/email", response_model=RevealedEmailResponse, responses=_NOT_FOUND)
def reveal_email(
    user_id: UUID, request: Request, response: Response,
    use_case: Annotated[RevealCustomerEmail, Depends(get_reveal_customer_email)],
    body: RevealEmailRequest | None = None,
) -> RevealedEmailResponse:
    """이메일 원문. 부를 때마다 감사 로그에 reveal_email(대상, 사유)이 남는다. 캐시하지 않는다."""
    setattr(request.state, REVEAL_TARGET, user_id)  # 사용자가 없어 404여도 원문 보기 시도로 남긴다
    setattr(request.state, REVEAL_REASON, body.reason if body else None)
    response.headers["Cache-Control"] = "no-store"
    try:
        return to_revealed_email_response(use_case.execute(RevealEmail(user_id=user_id)))
    except CustomerNotFound as e:
        raise HTTPException(404, str(e), headers={"Cache-Control": "no-store"}) from e


@router.get("/insights", response_model=InsightsResponse)
def insights(
    use_case: Annotated[GetServiceInsights, Depends(get_service_insights)],
    range_key: Annotated[InsightRange, Query(alias="range")] = "7d",
) -> InsightsResponse:
    """가입·프로젝트·작업 지표. 기간은 오늘·7일·30일(한국 날짜)."""
    return to_insights_response(use_case.execute(range_key))


@router.get("/insights/weekly-reports", response_model=WeeklyReportsResponse)
def weekly_reports(use_case: Annotated[GetWeeklyReports, Depends(get_weekly_reports)]) -> WeeklyReportsResponse:
    """devlog 주간 보고 최근 8주. 보고 폴더가 붙어 있지 않으면 connected=false."""
    return to_weekly_reports_response(use_case.execute())


@router.get("/llm-costs", response_model=LlmCostsResponse)
def llm_costs(
    use_case: Annotated[GetLlmCosts, Depends(get_get_llm_costs)],
    range_key: Annotated[InsightRange, Query(alias="range")] = "7d",
) -> LlmCostsResponse:
    """LLM 비용 합계(일별·작업 종류별, 한국 날짜). 기간은 today·7d·30d."""
    return to_llm_costs_response(use_case.execute(range_key))


@router.get("/feedback", response_model=FeedbackReportResponse)
def feedback(
    use_case: Annotated[GetFeedbackReport, Depends(get_feedback_report)],
    range_key: Annotated[InsightRange, Query(alias="range")] = "7d",
    consent_only: bool = False,
) -> FeedbackReportResponse:
    """숏폼 평가: 좋아요 비율, 아쉬워요 이유별 수, 최근 50개(메모, 동의 여부 포함). 기간은 today·7d·30d(한국 날짜).
    consent_only=true면 AI 개선에 동의한 프로젝트의 평가만 센다(평가 세트에는 이것만 쓴다)."""
    return to_feedback_report_response(use_case.execute(range_key, consent_only))


@router.get("/visits", response_model=VisitsResponse)
def visits(
    use_case: Annotated[GetVisits, Depends(get_visits)],
    range_key: Annotated[InsightRange, Query(alias="range")] = "7d",
) -> VisitsResponse:
    """일별 화면 방문(비콘)·API 요청 수, 상위 경로 20, 상위 참조 도메인 10, 국가별 수. 한국 날짜."""
    return to_visits_response(use_case.execute(range_key))


@router.get("/security", response_model=SecurityResponse)
def security(
    use_case: Annotated[GetSecurityReport, Depends(get_security_report)],
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> SecurityResponse:
    """지난 hours시간의 부적절한 접근 감지(R1~R6)와 등급별 수. 감지와 표시만 한다."""
    return to_security_response(use_case.execute(hours))


@router.get("/security/ip/{ip_hash}", response_model=IpRequestsResponse)
def ip_requests(
    use_case: Annotated[GetIpRequests, Depends(get_ip_requests)],
    ip_hash: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
) -> IpRequestsResponse:
    """그 ip_hash(32자 16진)의 최근 요청 100건, 최근 것부터."""
    return to_ip_requests_response(use_case.execute(ip_hash))


@router.get("/resources", response_model=ResourcesResponse)
def resources(use_case: Annotated[GetResources, Depends(get_get_resources)]) -> ResourcesResponse:
    """서버 리소스·GPU 작업자·작업 대기열·R2 사용량·API 할당량·IP별 요청 수. 열 때마다 읽는다.
    항목마다 {data, error}로 따로 실패한다. 느린 외부 항목(R2 목록·그래프 API)은 캐시하고 1.5초까지만 기다린다."""
    return to_resources_response(use_case.execute())
