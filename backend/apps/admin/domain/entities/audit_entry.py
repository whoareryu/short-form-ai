"""관리자 감사 로그 한 줄. 쓰기만 하고 고치거나 지우지 않는다."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from apps.admin.domain.value_objects.audit_action import AuditAction

MAX_PATH = 512


@dataclass(frozen=True)
class AuditEntry:
    id: UUID
    at: datetime
    actor_user_id: UUID | None  # 거절이면 거절된 사용자. 회원 삭제 기록과 삭제로 끊은 행은 None
    action: AuditAction
    path: str  # 질의 문자열 제외
    status: int
    target: str | None = None  # 예 user:<uuid>
    reason: str | None = None
    ip_hash: str | None = None  # 방문 로그(access_logs)와 같은 HMAC. 키(ACCESS_LOG_IP_KEY)가 없으면 None

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", self.path[:MAX_PATH])
