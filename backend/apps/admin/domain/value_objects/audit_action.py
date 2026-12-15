"""감사 로그에 남기는 관리자 행동."""

from enum import StrEnum


class AuditAction(StrEnum):
    VIEW = "view"  # 관리자 API 호출
    DENIED = "denied"  # 관리자가 아닌 계정의 호출(403 admin_only)
    REVEAL_EMAIL = "reveal_email"  # 이메일 원문 보기(대상 사용자와 사유를 함께)
