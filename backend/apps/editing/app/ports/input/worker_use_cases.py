"""작업자 유스케이스 입력 포트."""

from abc import ABC, abstractmethod

from apps.editing.app.dtos.job_dtos import (
    ArtifactUrlsCommand,
    ArtifactUrlsDto,
    ClaimedJobDto,
    ClaimJobCommand,
    CompleteJobCommand,
    FailJobCommand,
    JobLeaseDto,
    JobWorkerCommand,
    WorkerStatusDto,
)


class ClaimJob(ABC):
    @abstractmethod
    def execute(self, cmd: ClaimJobCommand) -> ClaimedJobDto | None: ...


class HeartbeatJob(ABC):
    @abstractmethod
    def execute(self, cmd: JobWorkerCommand) -> JobLeaseDto: ...


class CompleteJob(ABC):
    @abstractmethod
    def execute(self, cmd: CompleteJobCommand) -> None: ...


class FailJob(ABC):
    @abstractmethod
    def execute(self, cmd: FailJobCommand) -> None: ...


class IssueArtifactUrls(ABC):
    @abstractmethod
    def execute(self, cmd: ArtifactUrlsCommand) -> ArtifactUrlsDto: ...


class GetWorkerStatus(ABC):
    @abstractmethod
    def execute(self) -> WorkerStatusDto: ...
