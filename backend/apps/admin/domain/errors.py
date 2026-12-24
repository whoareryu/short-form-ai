"""admin 도메인 오류."""


class InvalidCursor(Exception):
    """고객 목록 커서를 읽을 수 없다(422)."""


class CustomerNotFound(Exception):
    """그 ID의 사용자가 없다(404)."""


class AlertSendFailed(Exception):
    """슬랙 웹훅으로 보내지 못했다. 메시지에 웹훅 주소를 넣지 않는다(실패 알림 로그로 나간다)."""


class ResourceUnavailable(Exception):
    """리소스 한 항목을 읽지 못했다(설정 없음, 외부 거절 등). 메시지는 화면에 그대로 보이므로 비밀 값을 넣지 않는다."""
