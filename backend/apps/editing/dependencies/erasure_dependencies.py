"""editing BC의 회원 삭제·보유기간 정리 조립. core의 AccountDataEraser를 editing 유스케이스로 구현한다."""

from uuid import UUID

from sqlalchemy.orm import Session

from apps.editing.adapter.outbound.repositories.sqlalchemy_project_data_store import SqlAlchemyProjectDataStore
from apps.editing.adapter.outbound.storage.r2_object_storage import create_r2_client
from apps.editing.adapter.outbound.storage.r2_prefix_storage import R2Prefixes, UnconfiguredPrefixes
from apps.editing.app.ports.input.erasure_use_cases import EraseOwnerProjects, PruneOldProjects
from apps.editing.app.ports.output.prefix_storage import PrefixStorage
from apps.editing.app.use_cases.erasure_use_cases import EraseOwnerProjectsService, PruneOldProjectsService
from core.matrix.grid_keymaker_secret_manager import get_settings
from core.matrix.grid_smith_erasure_manager import AccountDataEraser


def get_prefix_storage() -> PrefixStorage:
    s = get_settings()
    if not s.r2_endpoint_url or not s.r2_bucket:
        return UnconfiguredPrefixes()
    client = create_r2_client(s.r2_endpoint_url, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
    return R2Prefixes(client, s.r2_bucket)


def erase_owner_projects(session: Session, storage: PrefixStorage) -> EraseOwnerProjects:
    return EraseOwnerProjectsService(SqlAlchemyProjectDataStore(session), storage)


def prune_old_projects(session: Session, storage: PrefixStorage) -> PruneOldProjects:
    return PruneOldProjectsService(SqlAlchemyProjectDataStore(session), storage)


class EditingAccountEraser(AccountDataEraser):
    """사용자의 프로젝트·작업·평가·다운로드 행과 R2 projects/{id}/ 객체."""

    def __init__(self, storage: PrefixStorage) -> None:
        self._storage = storage

    def busy(self, db: Session, user_id: UUID) -> bool:
        return erase_owner_projects(db, self._storage).busy(user_id)

    def count(self, db: Session, user_id: UUID) -> dict[str, int]:
        return erase_owner_projects(db, self._storage).count(user_id)

    def erase(self, db: Session, user_id: UUID) -> dict[str, int]:
        return erase_owner_projects(db, self._storage).erase(user_id)
