"""처리기가 받는 작업과 도구, 재시도할 실패."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class Retryable(Exception):
    """잠깐 뒤 다시 하면 될 수 있는 실패(네트워크, 외부 서비스, 비용·시간 초과). fail(retryable=true)로 보고한다."""


class Rejected(Exception):
    """입력 자체가 받을 수 없어 다시 해도 같은 실패. fail(reason=코드)로 보고하고 백엔드는 그 사유로 프로젝트를 실패시킨다.

    reason은 계약(docs/spec/editing-worker-contract.md 2장)의 fail `reason` 값이다(예: source_too_long)."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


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
    # 원격 루프(runner.loop)가 True로 만든다: https와 허용 저장소 호스트만 받는다. False(로컬 한 파일 실행)면 file://도 연다
    remote: bool = False

    @property
    def source_url(self) -> str | None:
        return self.job.source_url
