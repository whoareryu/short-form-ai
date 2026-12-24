"""admin BC 조립."""

from functools import lru_cache
from typing import Annotated, Any

import boto3
import httpx
from botocore.config import Config
from fastapi import Depends
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.cache.ttl_cache import TtlCache
from apps.admin.adapter.outbound.graph.graph_usage_reader import CACHE_SECONDS as GRAPH_CACHE_SECONDS
from apps.admin.adapter.outbound.graph.graph_usage_reader import TIMEOUT_SECONDS as GRAPH_TIMEOUT_SECONDS
from apps.admin.adapter.outbound.graph.graph_usage_reader import GraphApiUsageReader
from apps.admin.adapter.outbound.readers.sql_job_queue_reader import SqlJobQueueReader
from apps.admin.adapter.outbound.storage.r2_storage_usage_reader import R2StorageUsageReader
from apps.admin.adapter.outbound.system.psutil_server_probe import PsutilServerProbe
from apps.admin.app.dtos.resource_dtos import ResourceSettings
from apps.admin.app.ports.input.resource_use_cases import GetResources
from apps.admin.app.ports.output.graph_usage_reader import GraphUsageReader
from apps.admin.app.ports.output.server_probe import ServerProbe
from apps.admin.app.ports.output.storage_usage_reader import StorageUsageReader
from apps.admin.app.use_cases.resource_use_cases import GetResourcesService

from apps.admin.adapter.outbound.clock.system_clock import SystemClock
from apps.admin.adapter.outbound.files.file_weekly_report_reader import FileWeeklyReportReader
from apps.admin.adapter.outbound.notify.slack_webhook_sender import SlackWebhookSender
from apps.admin.adapter.outbound.readers.sql_access_log_reader import SqlAccessLogReader
from apps.admin.adapter.outbound.readers.sql_customer_reader import SqlCustomerReader
from apps.admin.adapter.outbound.readers.sql_feedback_reader import SqlFeedbackReader
from apps.admin.adapter.outbound.readers.sql_llm_cost_reader import SqlLlmCostReader
from apps.admin.adapter.outbound.readers.sql_service_metrics_reader import SqlServiceMetricsReader
from apps.admin.adapter.outbound.readers.sql_user_reader import SqlUserReader
from apps.admin.adapter.outbound.repositories.sqlalchemy_audit_log import SqlAlchemyAuditLog
from apps.admin.adapter.outbound.repositories.sqlalchemy_sent_alert_log import SqlAlchemySentAlertLog
from apps.admin.app.dtos.admin_dtos import AdminCall
from apps.admin.app.ports.input.admin_use_cases import GetAdminMe, GetLlmCosts
from apps.admin.app.ports.input.alert_use_cases import SendSecurityAlerts
from apps.admin.app.ports.input.customer_use_cases import GetCustomer, ListCustomers, RevealCustomerEmail
from apps.admin.app.ports.input.feedback_use_cases import GetFeedbackReport
from apps.admin.app.ports.input.insight_use_cases import GetServiceInsights, GetWeeklyReports
from apps.admin.app.ports.input.visit_use_cases import GetIpRequests, GetSecurityReport, GetVisits
from apps.admin.app.use_cases.admin_use_cases import GetAdminMeService, GetLlmCostsService, RecordAdminCallService
from apps.admin.app.use_cases.alert_use_cases import SendSecurityAlertsService
from apps.admin.app.use_cases.customer_use_cases import (
    GetCustomerService,
    ListCustomersService,
    RevealCustomerEmailService,
)
from apps.admin.app.use_cases.feedback_use_cases import GetFeedbackReportService
from apps.admin.app.use_cases.insight_use_cases import GetServiceInsightsService, GetWeeklyReportsService
from apps.admin.app.use_cases.visit_use_cases import GetIpRequestsService, GetSecurityReportService, GetVisitsService
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import SessionDep, get_session_factory
from core.matrix.grid_operator_access_log_manager import request_ip_hash  # noqa: F401  감사 미들웨어가 쓴다
from core.matrix.grid_zion_session_manager import (  # noqa: F401  inbound가 쓰도록 다시 내보낸다
    ADMIN_ACTOR_ID,
    ADMIN_DENIED,
    CurrentAdminIdDep,
    current_admin_id,
)

STORAGE_CACHE_SECONDS = 300  # R2 목록은 무거워 5분 캐시


def get_get_admin_me(session: SessionDep) -> GetAdminMe:
    return GetAdminMeService(SqlUserReader(session))


def get_get_llm_costs(session: SessionDep) -> GetLlmCosts:
    return GetLlmCostsService(SqlLlmCostReader(session), SystemClock())


def get_feedback_report(session: SessionDep) -> GetFeedbackReport:
    return GetFeedbackReportService(SqlFeedbackReader(session), SystemClock())


def get_list_customers(session: SessionDep) -> ListCustomers:
    return ListCustomersService(SqlCustomerReader(session), SystemClock())


def get_get_customer(session: SessionDep) -> GetCustomer:
    return GetCustomerService(SqlCustomerReader(session), SystemClock())


def get_reveal_customer_email(session: SessionDep) -> RevealCustomerEmail:
    return RevealCustomerEmailService(SqlCustomerReader(session), SystemClock())


def get_service_insights(session: SessionDep) -> GetServiceInsights:
    return GetServiceInsightsService(SqlServiceMetricsReader(session), SystemClock())


def get_weekly_reports() -> GetWeeklyReports:
    return GetWeeklyReportsService(FileWeeklyReportReader(get_settings().devlog_reports_dir))


def get_visits(session: SessionDep) -> GetVisits:
    return GetVisitsService(SqlAccessLogReader(session), SystemClock())


def get_security_report(session: SessionDep) -> GetSecurityReport:
    return GetSecurityReportService(SqlAccessLogReader(session), SystemClock())


def get_ip_requests(session: SessionDep) -> GetIpRequests:
    return GetIpRequestsService(SqlAccessLogReader(session))


def record_admin_call(call: AdminCall) -> None:
    """요청 트랜잭션과 따로 commit한다. 거절(403)은 요청 트랜잭션이 롤백되어 같은 세션에 넣으면 사라진다.

    응답을 보내기 전에 부르므로 기록이 실패하면 응답도 500이 된다(기록 없는 관리자 조회가 생기지 않는다).
    """
    with get_session_factory().begin() as session:
        RecordAdminCallService(SqlAlchemyAuditLog(session), SystemClock()).execute(call)


def send_security_alerts(session: Session, webhook: str) -> SendSecurityAlerts:
    """타이머 명령(scripts/send_admin_alerts.py)이 쓴다. 관리자 화면 주소는 화면 허용 출처의 첫 번째."""
    admin_url = f"{get_settings().frontend_url}/admin/security"
    return SendSecurityAlertsService(SqlAccessLogReader(session), SqlAlchemySentAlertLog(session),
                                     SlackWebhookSender(webhook), SystemClock(), admin_url)


# --- 리소스·할당량. 외부 어댑터는 캐시를 지니므로 프로세스에 하나만 만든다 ---


@lru_cache(maxsize=1)
def get_server_probe() -> ServerProbe:
    return PsutilServerProbe()


@lru_cache(maxsize=1)
def get_storage_usage_reader() -> StorageUsageReader:
    s = get_settings()
    configured = s.r2_endpoint_url and s.r2_access_key_id and s.r2_secret_access_key.get_secret_value() and s.r2_bucket

    def client() -> Any:
        # 목록 한 쪽이 늦으면 그 측정만 실패한다. 재시도 한 번
        config = Config(signature_version="s3v4", connect_timeout=2, read_timeout=5,
                        retries={"max_attempts": 1, "mode": "standard"})
        return boto3.client("s3", endpoint_url=s.r2_endpoint_url, aws_access_key_id=s.r2_access_key_id,
                            aws_secret_access_key=s.r2_secret_access_key.get_secret_value(), region_name="auto",
                            config=config)

    return R2StorageUsageReader(client if configured else None, s.r2_bucket, SystemClock(),
                                TtlCache(STORAGE_CACHE_SECONDS))


@lru_cache(maxsize=1)
def get_graph_usage_reader() -> GraphUsageReader:
    return GraphApiUsageReader(get_settings().ig_messaging_token.get_secret_value(),
                               httpx.Client(timeout=GRAPH_TIMEOUT_SECONDS), SystemClock(), TtlCache(GRAPH_CACHE_SECONDS))


def get_get_resources(
    session: SessionDep,
    server: Annotated[ServerProbe, Depends(get_server_probe)],
    storage: Annotated[StorageUsageReader, Depends(get_storage_usage_reader)],
    graph: Annotated[GraphUsageReader, Depends(get_graph_usage_reader)],
) -> GetResources:
    s = get_settings()
    reader = SqlAccessLogReader(session)
    return GetResourcesService(
        server=server, storage=storage, graph=graph, jobs=SqlJobQueueReader(session), ips=reader,
        costs=SqlLlmCostReader(session), clock=SystemClock(),
        settings=ResourceSettings(llm_monthly_budget_usd=s.llm_monthly_budget_usd, ig_token_issued=s.ig_token_issued,
                                  worker_alive_seconds=s.worker_alive_seconds),
    )
