"""상태와 종류 열거형."""

from enum import StrEnum


class ProjectStatus(StrEnum):
    AWAITING_UPLOAD = "awaiting_upload"
    UPLOADED = "uploaded"
    PREPROCESSING = "preprocessing"
    AWAITING_PROTAGONIST = "awaiting_protagonist"
    ANALYZING = "analyzing"
    AWAITING_TRANSCRIPT_REVIEW = "awaiting_transcript_review"
    PLANNING = "planning"
    RENDERING = "rendering"
    DONE = "done"
    FAILED = "failed"


class ProjectKind(StrEnum):
    VIDEO = "video"
    PHOTO = "photo"


class MediaKind(StrEnum):
    SPEECH = "speech"
    SILENT = "silent"


class SubtitleStyle(StrEnum):
    FULL_SUBTITLE = "full_subtitle"
    HIGHLIGHT = "highlight"


class JobKind(StrEnum):
    PREPROCESS = "preprocess"
    ANALYZE = "analyze"
    PLAN = "plan"
    RENDER = "render"
    COMPOSE = "compose"
    PROMO_RENDER = "promo_render"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class FailureCode(StrEnum):
    JOB_FAILED = "job_failed"
    LEASE_EXPIRED = "lease_expired"
    WORKER_UNAVAILABLE = "worker_unavailable"  # 대기 기한 안에 작업자가 받지 않았다
    SOURCE_TOO_LONG = "source_too_long"  # 작업자가 원본 길이 상한(60분)을 넘었다고 알렸다. 다시 시도할 수 없다
