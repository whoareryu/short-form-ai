"""회원 한 명의 정보를 지운다. 메일로 받은 삭제 요구(개인정보 보호법 제36조, 10일 안)를 운영자가 손으로 처리한다.

탈퇴 API(DELETE /api/v1/auth/me)와 같은 삭제(identity DeleteAccount 유스케이스)를 쓴다. 지우는 것과 순서:
- R2: 그 사용자 프로젝트마다 projects/{id}/ 아래 객체(원본·산출물). DB보다 먼저 지운다(DB가 실패하면 다시 돌리면 된다)
- 행: editing_short_feedback, editing_short_downloads, editing_jobs, editing_projects(자막·인물 포함),
  auth_sessions, identity_users
- 남기는 행: access_logs.user_id, admin_audit_logs.actor_user_id는 보존 기록이라 행은 두고 사용자만 NULL로 끊는다
- 처리 결과는 admin_audit_logs에 action=user_delete, target=user:<id>, actor NULL, path=scripts/delete_user로 남긴다
기본은 지울 목록만 보여 준다(dry-run). --yes일 때만 한 트랜잭션으로 지운다. 처리 중 작업이 있으면 멈춘다.

운영 실행(운영 백엔드 컨테이너 안, 그 DB·R2 설정으로):
  docker exec -it cutpick-backend-1 python -m scripts.delete_user <이메일 | user id>         # 목록만
  docker exec -it cutpick-backend-1 python -m scripts.delete_user <이메일 | user id> --yes   # 실제 삭제
같은 이메일의 계정이 여럿이면 목록을 보여 주고 멈춘다(종료 코드 2). user id로 다시 돌린다.
종료 코드: 0 성공, 1 사용자 없음·R2 설정 없음, 2 계정이 여럿, 3 처리 중 작업이 있음.
"""

import argparse
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.storage.r2_prefix_storage import UnconfiguredPrefixes
from apps.editing.app.ports.output.prefix_storage import PrefixStorage
from apps.editing.dependencies.erasure_dependencies import get_prefix_storage
from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from apps.identity.app.ports.output.clock import Clock
from apps.identity.dependencies.identity_dependencies import get_delete_account
from apps.identity.domain.errors import AccountBusy
from core.matrix.grid_oracle_database_manager import get_session_factory
from scripts.account_erasers import default_account_erasers

AUDIT_PATH = "scripts/delete_user"


class FixedClock(Clock):
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def find_users(session: Session, who: str) -> list[UserOrm]:
    """user id면 그 행, 아니면 이메일(대소문자 무시)이 같은 행들."""
    try:
        return list(session.scalars(select(UserOrm).where(UserOrm.id == UUID(who))))
    except ValueError:
        return list(session.scalars(select(UserOrm).where(func.lower(UserOrm.email) == who.strip().lower())))


def print_plan(user: UserOrm, plan: dict[str, int]) -> None:
    print(f"사용자 {user.id} ({user.email or '이메일 없음'})")
    print("지울 행(_unlinked는 행은 두고 user_id만 NULL로 바꿀 기록):")
    for name, n in plan.items():
        if name != "r2_objects":
            print(f"  {name}: {n}")
    print(f"R2 객체: {plan.get('r2_objects', 0)} (프로젝트마다 projects/{{id}}/)")


def run(argv: list[str] | None, begin: Callable[[], AbstractContextManager[Session]],
        storage_factory: Callable[[], PrefixStorage], now: datetime) -> int:
    parser = argparse.ArgumentParser(description="회원 정보 삭제(기본은 목록만)")
    parser.add_argument("who", help="이메일 또는 user id")
    parser.add_argument("--yes", action="store_true", help="실제로 지운다")
    args = parser.parse_args(argv)

    with begin() as session:
        users = find_users(session, args.who)
        if not users:
            print(f"사용자를 찾지 못했다: {args.who}", file=sys.stderr)
            return 1
        if len(users) > 1:
            print("같은 이메일의 계정이 여럿이다. user id로 다시 돌린다:", file=sys.stderr)
            for u in users:
                print(f"  {u.id} {u.provider} 가입 {u.created_at:%Y-%m-%d}", file=sys.stderr)
            return 2
        storage = storage_factory()
        if isinstance(storage, UnconfiguredPrefixes):
            print("R2를 쓸 수 없다: R2 설정이 비어 있다", file=sys.stderr)
            return 1
        user = users[0]
        use_case = get_delete_account(session, default_account_erasers(storage), FixedClock(now))
        plan = use_case.plan(user.id)
        print_plan(user, plan)
        if not args.yes:
            print("목록만 보였다. 지우려면 --yes를 붙여 다시 돌린다.")
            return 0
        try:
            done = use_case.execute(user.id, AUDIT_PATH)
        except AccountBusy as e:
            print(f"지우지 않았다: {e}", file=sys.stderr)
            return 3
    print(f"삭제 완료: 사용자 {user.id}, 프로젝트 {done.get('editing_projects', 0)}개, "
          f"R2 객체 {done.get('r2_objects', 0)}개. 감사 기록 action=user_delete")
    return 0


def main() -> None:
    sys.exit(run(None, get_session_factory().begin, get_prefix_storage, datetime.now(UTC)))


if __name__ == "__main__":
    main()
