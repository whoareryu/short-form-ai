"""devlog 주간 보고 파일(weekly-<YYYY-Www>.json)을 읽는다. 운영에서는 읽기 전용 볼륨으로 붙는다(설계 3.2).

폴더 설정이 비었거나 폴더가 없으면 "연결 안 됨"(None). 읽지 못하는 파일은 건너뛴다.
"""

import json
import logging
from pathlib import Path

from apps.admin.app.dtos.insight_dtos import WeeklyReport
from apps.admin.app.ports.output.weekly_report_reader import WeeklyReportReader

logger = logging.getLogger(__name__)


class FileWeeklyReportReader(WeeklyReportReader):
    def __init__(self, folder: str) -> None:
        self._folder = Path(folder) if folder else None

    def latest(self, limit: int) -> list[WeeklyReport] | None:
        if self._folder is None or not self._folder.is_dir():
            return None
        reports = []
        for path in sorted(self._folder.glob("weekly-*.json"), reverse=True):  # 이름이 주 순서다(YYYY-Www)
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                reports.append(WeeklyReport(
                    week=data["week"], start=data["start"], end=data["end"], posts=data["posts"],
                    linked=len(data["linked"]), baseline_views=data["baseline_views"], suggest=data["suggest"],
                ))
            except (OSError, ValueError, KeyError, TypeError) as e:
                logger.warning("주간 보고를 읽지 못해 건너뛴다: %s (%s)", path.name, type(e).__name__)
                continue
            if len(reports) == limit:
                break
        return reports
