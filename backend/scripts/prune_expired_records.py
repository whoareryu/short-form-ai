"""보관 기간이 지난 기록을 지운다.

- 방문 로그(access_logs): 90일 넘은 것(docs/design/admin-dashboard.md 4.4)
- 로그인 세션(auth_sessions): 만료 시각(expires_at)이 지난 것. user_id_for가 expires_at > now만 받으므로 다시 쓰이지 않는다
- 관리자 열람 기록(admin_audit_logs): 730일 넘은 것(설계 2.4, 처리방침 "최소 2년")
- 숏폼 평가 메모(editing_short_feedback.note): 마지막으로 남기거나 고친 지(updated_at) 90일 넘은 것.
  행은 두고 메모만 비운다. 평가와 이유는 통계용으로 남는다(결정 2026-12-17, 처리방침)
- 인스타 자동 응답 기록(instagram_auto_replies): created_at이 30일 넘은 것. 발신자 id가 들어 있다.
  DM 24시간 한 번 판정과 메타 웹훅 재전송(최대 36시간)의 source_id 중복 방지보다 충분히 길다
- 프로젝트 기록(editing_projects와 딸린 작업·평가·다운로드 행, R2 projects/{id}/): 만든 지(created_at) 90일 넘은 것.
  받아쓰기·요청문·인물·결과 영상이 함께 지워진다. 처리 중 작업(queued·running)이 있는 프로젝트는 건너뛴다(결정 2026-12-21)
- 장기 미접속 계정: 마지막 로그인(identity_users.last_login_at)이 1년 넘은 것. 로그인 세션은 30일이면 끝나 다시
  로그인해야 하므로 마지막 로그인이 곧 마지막 이용이다. 탈퇴와 같은 삭제(DeleteAccount)를 쓰고 감사 기록 path는
  scripts/prune_expired_records. 처리 중 작업이 있는 계정은 건너뛴다(결정 2026-12-21)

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
from apps.editing.app.ports.output.prefix_storage import PrefixStorage
from apps.editing.dependencies.erasure_dependencies import get_prefix_storage
from apps.editing.dependencies.erasure_dependencies import prune_old_projects as old_projects
from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortFeedbackOrm
from apps.identity.dependencies.identity_dependencies import prune_inactive_accounts as inactive_accounts
from apps.instagram.adapter.outbound.orms.auto_reply_orm import InstagramAutoReplyOrm
from core.matrix.grid_oracle_database_manager import get_session_factory
from core.matrix.grid_operator_access_log_manager import AccessLogOrm
from core.matrix.grid_zion_session_manager import AuthSessionOrm
from scripts.account_erasers import default_account_erasers
from scripts.delete_user import FixedClock

ACCESS_LOG_DAYS = 90
AUDIT_LOG_DAYS = 730
FEEDBACK_NOTE_DAYS = 90
INSTAGRAM_REPLY_DAYS = 30
PROJECT_DAYS = 90
INACTIVE_ACCOUNT_DAYS = 365
AUDIT_PATH = "scripts/prune_expired_records"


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


def prune_old_projects(session: Session, now: datetime, storage: PrefixStorage | None = None) -> int:
    """지운 프로젝트 수. 건너뛴 수는 따로 알린다."""
    result = old_projects(session, storage or get_prefix_storage()).execute(now - timedelta(days=PROJECT_DAYS))
    if result["skipped"]:
        print(f"  처리 중 작업이 있어 건너뛴 프로젝트 {result['skipped']}개")
    return result["editing_projects"]


def prune_inactive_accounts(session: Session, now: datetime, storage: PrefixStorage | None = None) -> int:
    """지운 계정 수. 건너뛴 수는 따로 알린다."""
    use_case = inactive_accounts(session, default_account_erasers(storage), FixedClock(now))
    result = use_case.execute(now - timedelta(days=INACTIVE_ACCOUNT_DAYS), AUDIT_PATH)
    if result.skipped:
        print(f"  처리 중 작업이 있어 건너뛴 계정 {result.skipped}개")
    return result.deleted


Step = tuple[str, Callable[[Session, datetime], int], str]
STEPS: list[Step] = [
    ("방문 로그", prune_access_logs, f"{ACCESS_LOG_DAYS}일 넘은 것"),
    ("만료된 로그인 세션", prune_expired_sessions, "만료 시각이 지난 것"),
    ("관리자 열람 기록", prune_admin_audit_logs, f"{AUDIT_LOG_DAYS}일 넘은 것"),
    ("평가 메모", prune_feedback_notes, f"{FEEDBACK_NOTE_DAYS}일 넘은 것, 평가·이유는 남김"),
    ("인스타 자동 응답 기록", prune_instagram_auto_replies, f"{INSTAGRAM_REPLY_DAYS}일 넘은 것"),
    ("프로젝트 기록", prune_old_projects, f"만든 지 {PROJECT_DAYS}일 넘은 것, 처리 중은 건너뜀"),
    ("장기 미접속 계정", prune_inactive_accounts, f"마지막 로그인이 {INACTIVE_ACCOUNT_DAYS}일 넘은 것, 처리 중은 건너뜀"),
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
