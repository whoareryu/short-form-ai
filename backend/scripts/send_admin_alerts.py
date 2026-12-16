"""관리자 슬랙 알림: 최근 높음 등급 감지를 ADMIN_ALERT_WEBHOOK으로 보낸다(docs/design/admin-dashboard.md 5장 끝).

backend/deploy/cutpick-admin-alerts.timer가 15분마다 운영 백엔드 컨테이너 안에서 부른다: python -m scripts.send_admin_alerts
웹훅이 비면 아무것도 하지 않고 0. 보내기 실패는 기록하지 않고(다음 실행이 다시 보낸다) 1로 끝나 OnFailure 알림이 받는다.
"""

import sys

from apps.admin.dependencies.admin_dependencies import send_security_alerts
from apps.admin.domain.errors import AlertSendFailed
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_oracle_database_manager import get_session_factory


def main() -> int:
    webhook = get_settings().admin_alert_webhook.get_secret_value()
    if not webhook:
        print("관리자 알림: ADMIN_ALERT_WEBHOOK이 비어 있어 보내지 않는다")
        return 0
    try:
        with get_session_factory().begin() as session:
            run = send_security_alerts(session, webhook).execute()
    except AlertSendFailed as e:
        print(f"관리자 알림 보내기 실패: {e}", file=sys.stderr)
        return 1
    print(f"관리자 알림: {run.sent}건 보냄, {run.skipped}건 6시간 안이라 건너뜀, 보낸 기록 {run.pruned}줄 정리(7일)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
