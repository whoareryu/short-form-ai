"""다른 BC(editing)의 작업별 LLM 비용을 읽는 포트. 읽기만 한다."""

from abc import ABC, abstractmethod
from datetime import datetime

from apps.admin.app.dtos.admin_dtos import LlmCostRow


class LlmCostReader(ABC):
    @abstractmethod
    def daily_by_kind(self, since: datetime) -> list[LlmCostRow]:
        """since 뒤에 성공한 작업을 (한국 날짜, 작업 종류)로 묶는다. 날짜·종류 순."""
