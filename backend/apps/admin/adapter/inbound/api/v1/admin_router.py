"""관리자 API 라우터. 모든 경로가 라우터 단위로 관리자 판정을 거친다(라우트마다 걸면 하나를 빼먹을 수 있다)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends

from apps.admin.adapter.inbound.api.schemas.admin_schemas import (
    AdminMeResponse,
    AdminValidationErrorResponse,
    LlmCostsResponse,
)
from apps.admin.adapter.inbound.mappers.admin_mappers import to_llm_costs_response, to_me_response
from apps.admin.app.ports.input.admin_use_cases import GetAdminMe, GetLlmCosts
from apps.admin.dependencies.admin_dependencies import (
    CurrentAdminIdDep,
    current_admin_id,
    get_get_admin_me,
    get_get_llm_costs,
)

ADMIN_PREFIX = "/api/v1/admin"

router = APIRouter(prefix=ADMIN_PREFIX, tags=["admin"], dependencies=[Depends(current_admin_id)])


@router.get("/me", response_model=AdminMeResponse)
def me(user_id: CurrentAdminIdDep, use_case: Annotated[GetAdminMe, Depends(get_get_admin_me)]) -> AdminMeResponse:
    """화면이 관리자인지 확인한다."""
    return to_me_response(use_case.execute(user_id))


@router.get("/llm-costs", response_model=LlmCostsResponse, responses={
    422: {"model": AdminValidationErrorResponse, "description": "기간이 today·7d·30d가 아님"}})
def llm_costs(use_case: Annotated[GetLlmCosts, Depends(get_get_llm_costs)],
              range: Literal["today", "7d", "30d"] = "7d") -> LlmCostsResponse:
    """LLM 비용 합계(일별·작업 종류별, 한국 날짜). 기간은 today·7d·30d."""
    return to_llm_costs_response(use_case.execute(range))
