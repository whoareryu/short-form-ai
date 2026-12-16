"""90일 넘은 방문 로그(access_logs)를 지운다(docs/design/admin-dashboard.md 4.4).

매일 도는 DB 백업(backup_db.sh)이 백업 뒤에 운영 백엔드 컨테이너 안에서 부른다: python -m scripts.prune_access_logs
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from core.matrix.grid_oracle_database_manager import get_session_factory
from core.matrix.grid_operator_access_log_manager import AccessLogOrm

KEEP_DAYS = 90


def prune_access_logs(session: Session, now: datetime) -> int:
    """지운 행 수를 돌려준다. commit은 부르는 쪽이 한다."""
    result = session.execute(delete(AccessLogOrm).where(AccessLogOrm.at < now - timedelta(days=KEEP_DAYS)))
    return result.rowcount


def main() -> None:
    with get_session_factory().begin() as session:
        print(f"방문 로그 정리: {prune_access_logs(session, datetime.now(UTC))}줄 지움({KEEP_DAYS}일 넘은 것)")


if __name__ == "__main__":
    main()
