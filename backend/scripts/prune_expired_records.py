"""보관 기간이 지난 기록을 지운다.

- 방문 로그(access_logs): 90일 넘은 것(docs/design/admin-dashboard.md 4.4)
- 로그인 세션(auth_sessions): 만료 시각(expires_at)이 지난 것. user_id_for가 expires_at > now만 받으므로 다시 쓰이지 않는다
- 관리자 열람 기록(admin_audit_logs): 730일 넘은 것(설계 2.4, 처리방침 "최소 2년")
- 숏폼 평가 메모(editing_short_feedback.note): 마지막으로 남기거나 고친 지(updated_at) 90일 넘은 것.
  행은 두고 메모만 비운다. 평가와 이유는 통계용으로 남는다(결정 2026-12-17, 처리방침)
- 인스타 자동 응답 기록(instagram_auto_replies): created_at이 30일 넘은 것. 발신자 id가 들어 있다.
  DM 24시간 한 번 판정과 메타 웹훅 재전송(최대 36시간)의 source_id 중복 방지보다 충분히 길다

매일 도는 DB 백업(backup_db.sh)이 백업 뒤에 운영 백엔드 컨테이너 안에서 부른다: python -m scripts.prune_expired_records
단계마다 따로 commit한다. 하나가 실패해도 나머지를 시도하고, 실패가 있으면 종료 코드 1로 끝난다.
"""

import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.orms.audit_log_orm import AdminAuditLogOrm
from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortFeedbackOrm
from apps.instagram.adapter.outbound.orms.auto_reply_orm import InstagramAutoReplyOrm
from core.matrix.grid_oracle_database_manager import get_session_factory
from core.matrix.grid_operator_access_log_manager import AccessLogOrm
from core.matrix.grid_zion_session_manager import AuthSessionOrm

ACCESS_LOG_DAYS = 90
AUDIT_LOG_DAYS = 730
FEEDBACK_NOTE_DAYS = 90
INSTAGRAM_REPLY_DAYS = 30


def prune_access_logs(session: Session, now: datetime) -> int:
    """지운 행 수를 돌려준다. commit은 부르는 쪽이 한다(아래 둘도 같다)."""
    return session.execute(delete(AccessLogOrm).where(AccessLogOrm.at < now - timedelta(days=ACCESS_LOG_DAYS))).rowcount


def prune_expired_sessions(session: Session, now: datetime) -> int:
    return session.execute(delete(AuthSessionOrm).where(AuthSessionOrm.expires_at <= now)).rowcount


def prune_admin_audit_logs(session: Session, now: datetime) -> int:
    return session.execute(
        delete(AdminAuditLogOrm).where(AdminAuditLogOrm.at < now - timedelta(days=AUDIT_LOG_DAYS))
    ).rowcount


def prune_feedback_notes(session: Session, now: datetime) -> int:
    """메모를 비운 평가 수. updated_at은 그대로 둔다(사용자가 고친 시각이라서)."""
    return session.execute(
        update(ShortFeedbackOrm)
        .where(ShortFeedbackOrm.note.is_not(None),
               ShortFeedbackOrm.updated_at < now - timedelta(days=FEEDBACK_NOTE_DAYS))
        .values(note=None)
    ).rowcount


def prune_instagram_auto_replies(session: Session, now: datetime) -> int:
    return session.execute(delete(InstagramAutoReplyOrm).where(
        InstagramAutoReplyOrm.created_at < now - timedelta(days=INSTAGRAM_REPLY_DAYS))).rowcount


Step = tuple[str, Callable[[Session, datetime], int], str]
STEPS: list[Step] = [
    ("방문 로그", prune_access_logs, f"{ACCESS_LOG_DAYS}일 넘은 것"),
    ("만료된 로그인 세션", prune_expired_sessions, "만료 시각이 지난 것"),
    ("관리자 열람 기록", prune_admin_audit_logs, f"{AUDIT_LOG_DAYS}일 넘은 것"),
    ("평가 메모", prune_feedback_notes, f"{FEEDBACK_NOTE_DAYS}일 넘은 것, 평가·이유는 남김"),
    ("인스타 자동 응답 기록", prune_instagram_auto_replies, f"{INSTAGRAM_REPLY_DAYS}일 넘은 것"),
]


def run(begin: Callable[[], AbstractContextManager[Session]], now: datetime, steps: list[Step] = STEPS) -> int:
    """단계마다 begin()으로 연 트랜잭션에서 지운다. 모두 성공하면 0, 하나라도 실패하면 1."""
    failed = False
    for label, prune, rule in steps:
        try:
            with begin() as session:
                print(f"{label} 정리: {prune(session, now)}줄 지움({rule})")
        except Exception as e:  # noqa: BLE001  나머지 단계를 계속하고 종료 코드로 알린다
            failed = True
            print(f"{label} 정리 실패: {e!r}", file=sys.stderr)
    return 1 if failed else 0


def main() -> None:
    sys.exit(run(get_session_factory().begin, datetime.now(UTC)))


if __name__ == "__main__":
    main()
