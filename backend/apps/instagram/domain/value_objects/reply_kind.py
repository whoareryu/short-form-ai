"""자동 응답의 종류와 처리 결과."""

from enum import StrEnum


class ReplyKind(StrEnum):
    COMMENT = "comment"  # 릴스 댓글 → 비공개 답장
    DM = "dm"  # 계정으로 온 메시지 → 답장


class ReplyResult(StrEnum):
    PENDING = "pending"  # 저장했고 백그라운드에서 보낼 차례
    SENT = "sent"
    SKIPPED = "skipped"  # 키워드 없음, 24시간 안에 이미 답함
    FAILED = "failed"
