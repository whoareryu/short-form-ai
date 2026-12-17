"""admin BC 조립."""

from sqlalchemy.orm import Session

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
