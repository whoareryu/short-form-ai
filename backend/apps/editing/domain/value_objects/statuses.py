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


# 사용자 한도가 세는 "진행 중": 작업자가 처리하고 있거나 처리할 차례인 상태. 사진 프로젝트도
# uploaded → planning(compose) → rendering(promo_render)이라 같은 집합이다. 업로드 대기(awaiting_upload)와
# 사용자 선택 대기(awaiting_protagonist, awaiting_transcript_review)는 세지 않는다(삭제 API가 없어 멈춘 프로젝트가 막지 않게).
WORKING_STATUSES = frozenset({
    ProjectStatus.UPLOADED, ProjectStatus.PREPROCESSING, ProjectStatus.ANALYZING,
    ProjectStatus.PLANNING, ProjectStatus.RENDERING,
})


class ProjectKind(StrEnum):
    VIDEO = "video"
    PHOTO = "photo"
    TRAVEL = "travel"  # 여행일지(사진만). 사진 홍보 영상과 같은 compose → promo_render를 탄다
    TRAVEL_VIDEO = "travel_video"  # 여행일지에 클립이 하나 이상 섞였다. diary_compose → diary_render를 탄다
    VLOG = "vlog"  # 브이로그. 여행일지 영상과 같은 엔진, 모드만 다르다


PHOTO_KINDS = (ProjectKind.PHOTO, ProjectKind.TRAVEL)  # 원본 영상 대신 사진을 올리는 종류
DIARY_KINDS = (ProjectKind.TRAVEL_VIDEO, ProjectKind.VLOG)  # 사진·클립을 섞어 올리는 종류(클립 1개 이상)
INPUT_KINDS = PHOTO_KINDS + DIARY_KINDS  # 원본 영상 하나 대신 inputs/{n}.{ext}를 여러 개 올리는 종류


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
    DIARY_COMPOSE = "diary_compose"
    DIARY_RENDER = "diary_render"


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
    CLIPS_TOO_LONG = "clips_too_long"  # 작업자가 클립 길이 상한(1개 3분, 합계 10분)을 넘었다고 알렸다. 다시 시도할 수 없다
