"""editing_jobs를 테이블 이름으로 읽는다(읽기 전용, editing BC를 import하지 않는다).

관리 BC만의 예외다(docs/ARCHITECTURE.md 4절). 열 이름이 바뀌면 통합 테스트가 깨진다.
성공한 작업의 완료 시각은 updated_at이다(성공 뒤에는 바뀌지 않는다).
"""

from datetime import datetime

from sqlalchemy import DateTime, Numeric, String, column, func, select, table
from sqlalchemy.orm import Session

from apps.admin.app.dtos.admin_dtos import LlmCostRow
from apps.admin.app.ports.output.llm_cost_reader import LlmCostReader
from apps.admin.domain.value_objects.report_range import SERVICE_TZ

_jobs = table("editing_jobs", column("kind", String), column("status", String),
              column("updated_at", DateTime(timezone=True)), column("llm_cost_usd", Numeric(asdecimal=False)))


class SqlLlmCostReader(LlmCostReader):
    def __init__(self, session: Session) -> None:
        self._session = session

    def daily_by_kind(self, since: datetime) -> list[LlmCostRow]:
        day = func.date(func.timezone(SERVICE_TZ.key, _jobs.c.updated_at))
        cost = _jobs.c.llm_cost_usd
        with self._session.begin_nested():  # 리소스 화면의 항목 격리(실패해도 요청 트랜잭션이 산다)
            rows = self._session.execute(
                select(day, _jobs.c.kind, func.coalesce(func.sum(cost), 0), func.count(),
                       func.count() - func.count(cost))
                .where(_jobs.c.status == "succeeded", _jobs.c.updated_at >= since)
                .group_by(day, _jobs.c.kind)
                .order_by(day, _jobs.c.kind)
            ).all()
        return [LlmCostRow(day=d, kind=k, cost_usd=float(c), jobs=n, unreported_jobs=u) for d, k, c, n, u in rows]
