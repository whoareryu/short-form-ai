"""처리기가 받는 작업과 도구, 재시도할 실패."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class Retryable(Exception):
    """잠깐 뒤 다시 하면 될 수 있는 실패(네트워크, 외부 서비스, 비용·시간 초과). fail(retryable=true)로 보고한다."""


@dataclass
class Job:
    job_id: str
    project_id: str
    kind: str
    attempt: int
    payload: dict[str, Any]
    source_url: str | None = None


@dataclass
class Context:
    """처리기가 쓰는 도구. 원본 URL은 heartbeat가 새로 받으면 바뀐다."""

    job: Job
    # (put 이름 목록, get 이름 목록) -> {"put": {이름: URL}, "get": {이름: URL}}
    artifact_urls: Callable[[list[str], list[str]], dict] = field(repr=False)

    @property
    def source_url(self) -> str | None:
        return self.job.source_url
