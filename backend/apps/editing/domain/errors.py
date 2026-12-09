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


class StorageUnavailable(EditingError):
    """객체 저장소에 접근할 수 없다(일시 장애)."""
