"""관리자 슬랙 알림 실행 결과."""

from pydantic import BaseModel


class AlertRun(BaseModel):
    sent: int = 0  # 이번에 보낸 감지 수
    skipped: int = 0  # 6시간 안에 이미 보내 건너뛴 수
    pruned: int = 0  # 지운 오래된 보낸 기록 수
