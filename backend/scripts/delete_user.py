"""회원 한 명의 정보를 지운다. 메일로 받은 삭제 요구(개인정보 보호법 제36조, 10일 안)를 운영자가 손으로 처리한다.

기본은 지울 목록만 보여 준다(dry-run). --yes일 때만 한 트랜잭션으로 지운다.
- R2: 그 사용자 프로젝트마다 projects/{id}/ 아래 객체(원본·산출물). DB보다 먼저 지운다(DB가 실패하면 다시 돌리면 된다)
- 지우는 행(순서): editing_short_feedback, editing_short_downloads, editing_jobs, editing_projects(자막·인물 포함),
  auth_sessions, identity_users. BC 사이 FK는 없고 평가·다운로드만 프로젝트에 CASCADE로 묶여 있다
- 남기는 행: access_logs.user_id, admin_audit_logs.actor_user_id는 보존 기록이라 행은 두고 사용자만 NULL로 끊는다
- 처리 결과는 admin_audit_logs에 action=user_delete, target=user:<id>, actor NULL(스크립트)로 남긴다

운영 실행(운영 백엔드 컨테이너 안, 그 DB·R2 설정으로):
  docker exec -it cutpick-backend-1 python -m scripts.delete_user <이메일 | user id>         # 목록만
  docker exec -it cutpick-backend-1 python -m scripts.delete_user <이메일 | user id> --yes   # 실제 삭제
같은 이메일의 계정이 여럿이면 목록을 보여 주고 멈춘다(종료 코드 2). user id로 다시 돌린다.
종료 코드: 0 성공, 1 사용자 없음·R2 설정 없음, 2 계정이 여럿.
"""

import argparse
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from apps.admin.adapter.outbound.orms.audit_log_orm import AdminAuditLogOrm
from apps.editing.adapter.outbound.orms.job_orm import JobOrm
from apps.editing.adapter.outbound.orms.project_orm import ProjectOrm
from apps.editing.adapter.outbound.orms.short_feedback_orm import ShortDownloadOrm, ShortFeedbackOrm
from apps.identity.adapter.outbound.orms.user_orm import UserOrm
from core.matrix.grid_oracle_database_manager import get_session_factory
from core.matrix.grid_operator_access_log_manager import AccessLogOrm
from core.matrix.grid_zion_session_manager import AuthSessionOrm

AUDIT_ACTION = "user_delete"
AUDIT_PATH = "scripts/delete_user"


class Prefixes(Protocol):
    def count(self, prefix: str) -> int: ...

    def delete(self, prefix: str) -> int: ...


class R2Prefixes:
    """R2 접두어 아래 객체를 세고 지운다."""

    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def _keys(self, prefix: str) -> list[str]:
        pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket, Prefix=prefix)
        return [o["Key"] for page in pages for o in page.get("Contents", [])]

    def count(self, prefix: str) -> int:
        return len(self._keys(prefix))

    def delete(self, prefix: str) -> int:
        keys = self._keys(prefix)
        for i in range(0, len(keys), 1000):  # delete_objects는 한 번에 1000개까지
            batch = [{"Key": k} for k in keys[i:i + 1000]]
            response = self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": batch, "Quiet": True})
            if response.get("Errors"):
                raise RuntimeError(f"R2 객체 삭제 실패: {response['Errors'][:3]}")
        return len(keys)


def r2_prefixes() -> Prefixes:
    from apps.editing.adapter.outbound.storage.r2_object_storage import create_r2_client
    from core.matrix.grid_keymaker_secret_manager import get_settings

    s = get_settings()
    if not s.r2_endpoint_url or not s.r2_bucket:
        raise RuntimeError("R2 설정이 비어 있다")
    client = create_r2_client(s.r2_endpoint_url, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
    return R2Prefixes(client, s.r2_bucket)


def find_users(session: Session, who: str) -> list[UserOrm]:
    """user id면 그 행, 아니면 이메일(대소문자 무시)이 같은 행들."""
    try:
        return list(session.scalars(select(UserOrm).where(UserOrm.id == UUID(who))))
    except ValueError:
        return list(session.scalars(select(UserOrm).where(func.lower(UserOrm.email) == who.strip().lower())))


@dataclass
class Plan:
    user_id: UUID
    email: str | None
    project_ids: list[UUID]
    rows: dict[str, int]  # 지울 행 수(테이블 이름 → 수)
    unlinked: dict[str, int]  # 사용자만 NULL로 끊을 행 수
    objects: dict[str, int]  # R2 접두어 → 객체 수


def _count(session: Session, orm: Any, where: Any) -> int:
    return session.scalar(select(func.count()).select_from(orm).where(where)) or 0


def make_plan(session: Session, user: UserOrm, storage: Prefixes) -> Plan:
    uid = user.id
    project_ids = list(session.scalars(select(ProjectOrm.id).where(ProjectOrm.owner_id == uid)))
    in_projects = ProjectOrm.id.in_(project_ids)
    rows = {
        "editing_short_feedback": _count(session, ShortFeedbackOrm, ShortFeedbackOrm.project_id.in_(project_ids)),
        "editing_short_downloads": _count(session, ShortDownloadOrm, ShortDownloadOrm.project_id.in_(project_ids)),
        "editing_jobs": _count(session, JobOrm, JobOrm.project_id.in_(project_ids)),
        "editing_projects": _count(session, ProjectOrm, in_projects),
        "auth_sessions": _count(session, AuthSessionOrm, AuthSessionOrm.user_id == uid),
        "identity_users": 1,
    }
    unlinked = {
        "access_logs": _count(session, AccessLogOrm, AccessLogOrm.user_id == uid),
        "admin_audit_logs": _count(session, AdminAuditLogOrm, AdminAuditLogOrm.actor_user_id == uid),
    }
    objects = {f"projects/{p}/": storage.count(f"projects/{p}/") for p in project_ids}
    return Plan(uid, user.email, project_ids, rows, unlinked, objects)


def print_plan(plan: Plan) -> None:
    print(f"사용자 {plan.user_id} ({plan.email or '이메일 없음'})")
    print("지울 행:")
    for table, n in plan.rows.items():
        print(f"  {table}: {n}")
    print("행은 두고 user_id만 NULL로 바꿀 기록:")
    for table, n in plan.unlinked.items():
        print(f"  {table}: {n}")
    print(f"R2 객체: {sum(plan.objects.values())} (프로젝트 {len(plan.project_ids)}개의 projects/{{id}}/)")


def execute(session: Session, plan: Plan, storage: Prefixes, now: datetime) -> int:
    """R2를 먼저 지우고 DB 행을 FK 순서대로 지운다. 지운 R2 객체 수를 돌려준다. commit은 부르는 쪽이 한다."""
    removed = sum(storage.delete(prefix) for prefix in plan.objects)
    uid, ids = plan.user_id, plan.project_ids
    session.execute(delete(ShortFeedbackOrm).where(ShortFeedbackOrm.project_id.in_(ids)))
    session.execute(delete(ShortDownloadOrm).where(ShortDownloadOrm.project_id.in_(ids)))
    session.execute(delete(JobOrm).where(JobOrm.project_id.in_(ids)))
    session.execute(delete(ProjectOrm).where(ProjectOrm.id.in_(ids)))
    session.execute(delete(AuthSessionOrm).where(AuthSessionOrm.user_id == uid))
    session.execute(update(AccessLogOrm).where(AccessLogOrm.user_id == uid).values(user_id=None))
    session.execute(update(AdminAuditLogOrm).where(AdminAuditLogOrm.actor_user_id == uid).values(actor_user_id=None))
    session.execute(delete(UserOrm).where(UserOrm.id == uid))
    reason = (f"projects={len(ids)} jobs={plan.rows['editing_jobs']} "
              f"sessions={plan.rows['auth_sessions']} r2={removed}")
    session.add(AdminAuditLogOrm(id=uuid4(), at=now, actor_user_id=None, action=AUDIT_ACTION,
                                 target=f"user:{uid}", path=AUDIT_PATH, status=200, reason=reason[:100]))
    session.flush()
    return removed


def run(argv: list[str] | None, begin: Callable[[], AbstractContextManager[Session]],
        storage_factory: Callable[[], Prefixes], now: datetime) -> int:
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
        try:
            storage = storage_factory()
        except RuntimeError as e:
            print(f"R2를 쓸 수 없다: {e}", file=sys.stderr)
            return 1
        plan = make_plan(session, users[0], storage)
        print_plan(plan)
        if not args.yes:
            print("목록만 보였다. 지우려면 --yes를 붙여 다시 돌린다.")
            return 0
        removed = execute(session, plan, storage, now)
    print(f"삭제 완료: 사용자 {plan.user_id}, 프로젝트 {len(plan.project_ids)}개, R2 객체 {removed}개. "
          f"감사 기록 action={AUDIT_ACTION}")
    return 0


def main() -> None:
    sys.exit(run(None, get_session_factory().begin, r2_prefixes, datetime.now(UTC)))


if __name__ == "__main__":
    main()
