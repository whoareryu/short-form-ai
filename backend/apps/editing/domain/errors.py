"""editing BC 도메인 오류."""


class EditingError(Exception):
    """editing BC 오류의 기반."""


class ProjectNotFound(EditingError):
    pass


class JobNotFound(EditingError):
    pass


class InvalidStateTransition(EditingError):
    pass


class InvalidUpload(EditingError):
    pass


class UploadIncomplete(EditingError):
    pass


class UnknownPerson(EditingError):
    pass


class TooManyMergedPersons(EditingError):
    """합친 인물 묶음의 원래 인물 수가 주인공 상한을 넘는다(그 묶음은 주인공으로 고를 수 없다)."""


class UnknownSegment(EditingError):
    pass


class UnknownShort(EditingError):
    pass


class InvalidJobResult(EditingError):
    pass


class LeaseLost(EditingError):
    pass


class InvalidArtifactName(EditingError):
    pass


class InvalidValue(EditingError):
    pass


class RetryLimitExceeded(EditingError):
    """사용자 재시도 횟수를 모두 썼다."""


class TooManyActiveProjects(EditingError):
    """사용자의 진행 중(완료·실패 아닌) 프로젝트가 상한에 닿았다."""


class DailyProjectLimitReached(EditingError):
    """사용자가 최근 24시간에 만든 프로젝트가 상한에 닿았다."""


class ServiceBusy(EditingError):
    """서비스 전체의 진행 중 프로젝트가 상한에 닿았다(작업자 한 대가 감당할 만큼만 받는다)."""


class StorageUnavailable(EditingError):
    """객체 저장소에 접근할 수 없다(일시 장애)."""


class UnknownTrack(EditingError):
    pass


class TracksUnavailable(EditingError):
    """전처리 결과에 인물별 트랙 목록이 없어(예전 작업자) 인물을 나눌 수 없다."""
