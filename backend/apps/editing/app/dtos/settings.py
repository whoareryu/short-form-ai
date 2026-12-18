"""유스케이스 정책 설정."""

from pydantic import BaseModel


class EditingSettings(BaseModel):
    max_upload_bytes: int
    max_photo_bytes: int = 15 * 1024 * 1024  # 사진 한 장 상한
    max_clip_bytes: int = 2 * 1024 ** 3  # 여행일지 영상·브이로그 클립 하나 상한
    max_diary_total_bytes: int = 4 * 1024 ** 3  # 여행일지 영상·브이로그 입력(사진 + 클립) 합계 상한
    presign_expires_seconds: int
    upload_presign_expires_seconds: int = 1800  # 사용자 업로드 PUT URL만. 나머지 URL은 presign_expires_seconds
    # 나눠 올리기 파트 크기. S3·R2 최소 5MiB보다 크고, 실패한 파트를 다시 올리는 양이 작게 16MiB(5GiB면 320파트)
    upload_part_bytes: int = 16 * 1024 * 1024
    job_lease_seconds: int
    job_max_attempts: int
    job_queue_timeout_seconds: int = 7200  # 받을 수 있게 된 뒤 이만큼 아무도 받지 않으면 작업·프로젝트 실패
    worker_alive_seconds: int = 600  # 이 안에 claim이 있었거나 리스가 남은 작업이 있으면 작업자가 살아 있어 대기 기한을 적용하지 않는다
    retry_backoff_seconds: int = 30  # 재시도 대기 = 이 값 * 시도 횟수
    max_shorts: int = 5
    max_short_seconds: float = 180
    max_active_projects_per_user: int = 3  # 진행 중(작업자 처리 상태, WORKING_STATUSES) 프로젝트 상한
    max_daily_projects_per_user: int = 10  # 최근 24시간에 만들 수 있는 프로젝트 수
    max_active_projects_total: int = 20  # 서비스 전체 진행 중(WORKING_STATUSES) 프로젝트 상한. 넘으면 생성 429
    max_project_retries: int = 3  # 사용자 재시도(POST /retry) 상한. 프로젝트마다 센다
