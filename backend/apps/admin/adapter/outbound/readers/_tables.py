"""다른 BC와 core의 테이블을 이름으로 가리킨다(읽기 전용, 그 코드를 import하지 않는다).

관리 BC만의 예외다(docs/ARCHITECTURE.md 4절). 열 이름이 바뀌면 통합 테스트가 깨진다(실제 마이그레이션 뒤 스키마로 돈다).
이름(name)·파일 이름·자막·요청문 열은 일부러 적지 않는다(설계 docs/design/admin-dashboard.md 2.2).
"""

from sqlalchemy import BigInteger, DateTime, Integer, String, Uuid, column, table
from sqlalchemy.dialects.postgresql import JSONB

users = table(
    "identity_users",
    column("id", Uuid), column("provider", String), column("email", String), column("nickname", String),
    column("created_at", DateTime(timezone=True)), column("last_login_at", DateTime(timezone=True)),
)
projects = table(
    "editing_projects",
    column("id", Uuid), column("owner_id", Uuid), column("kind", String), column("status", String),
    column("size_bytes", BigInteger), column("shorts", JSONB), column("failed_stage", String),
    column("failure_code", String), column("retry_count", Integer),
    column("created_at", DateTime(timezone=True)), column("updated_at", DateTime(timezone=True)),
)
# 사진 계열 프로젝트 종류(사진 홍보, 여행일지, 여행일지 영상, 브이로그). 관리 화면은 photo_projects 하나로 센다(영상 + 사진 = 전체)
PHOTO_KINDS = ("photo", "travel", "travel_video", "vlog")

jobs = table(
    "editing_jobs",
    column("kind", String), column("status", String), column("attempts", Integer), column("worker_id", String),
    column("created_at", DateTime(timezone=True)), column("claimed_at", DateTime(timezone=True)),
    column("updated_at", DateTime(timezone=True)), column("lease_expires_at", DateTime(timezone=True)),
)
sessions = table("auth_sessions", column("user_id", Uuid), column("expires_at", DateTime(timezone=True)))
