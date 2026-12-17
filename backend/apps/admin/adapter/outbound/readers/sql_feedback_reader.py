"""editing_short_feedback을 테이블 이름으로 읽는다(읽기 전용, editing BC를 import하지 않는다).

관리 BC만의 예외다(docs/ARCHITECTURE.md 4절). 열 이름이 바뀌면 통합 테스트가 깨진다.
기간은 마지막으로 남기거나 고친 시각(updated_at)으로 자른다.
AI 개선 동의는 editing_projects.training_consent에서 읽는다(project_id로 잇는다).
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Select, String, Text, Uuid, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from apps.admin.app.dtos.feedback_dtos import FeedbackCounts, FeedbackRow
from apps.admin.app.ports.output.feedback_reader import FeedbackReader

_feedback = table(
    "editing_short_feedback",
    column("project_id", Uuid), column("short_id", String), column("rating", String), column("reasons", JSONB),
    column("note", Text), column("updated_at", DateTime(timezone=True)),
)
_projects = table("editing_projects", column("id", Uuid), column("training_consent", Boolean))


def _scoped(query: Select, since: datetime, consent_only: bool) -> Select:
    """프로젝트와 이어 기간(와 동의)으로 거른다."""
    query = query.select_from(_feedback.join(_projects, _projects.c.id == _feedback.c.project_id)).where(
        _feedback.c.updated_at >= since)
    return query.where(_projects.c.training_consent) if consent_only else query


class SqlFeedbackReader(FeedbackReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def counts(self, since: datetime, consent_only: bool) -> FeedbackCounts:
        f = _feedback.c
        ratings = dict(self._session.execute(
            _scoped(select(f.rating, func.count()), since, consent_only).group_by(f.rating)).all())
        reasons = _scoped(select(func.jsonb_array_elements_text(f.reasons).label("reason")), since,
                          consent_only).subquery()  # 평가 한 줄의 이유들을 줄마다 펼친다
        n = func.count().label("n")
        rows = self._session.execute(
            select(reasons.c.reason, n).group_by(reasons.c.reason).order_by(n.desc(), reasons.c.reason)).all()
        return FeedbackCounts(good=ratings.get("good", 0), bad=ratings.get("bad", 0), reasons=dict(rows))

    def recent(self, since: datetime, limit: int, consent_only: bool) -> list[FeedbackRow]:
        f = _feedback.c
        query = select(f.project_id, f.short_id, f.rating, f.reasons, f.note, _projects.c.training_consent,
                       f.updated_at)
        rows = self._session.execute(
            _scoped(query, since, consent_only).order_by(f.updated_at.desc(), f.project_id, f.short_id).limit(limit)
        ).all()
        return [FeedbackRow(project_id=p, short_id=s, rating=r, reasons=rs, note=n, training_consent=c, updated_at=u)
                for p, s, r, rs, n, c, u in rows]
