"""프로젝트 기록 삭제 유스케이스 구현."""

from datetime import datetime
from uuid import UUID

from apps.editing.app.ports.input.erasure_use_cases import EraseOwnerProjects, PruneOldProjects
from apps.editing.app.ports.output.prefix_storage import PrefixStorage
from apps.editing.app.ports.output.project_data_store import ProjectDataStore

R2_OBJECTS = "r2_objects"


def project_prefix(project_id: UUID) -> str:
    return f"projects/{project_id}/"


def _erase(store: ProjectDataStore, storage: PrefixStorage, ids: list[UUID]) -> dict[str, int]:
    """R2를 먼저 지운다. DB가 실패하면 행이 남아 다시 돌리면 된다(반대면 주인 없는 영상이 남는다)."""
    removed = sum(storage.delete(project_prefix(p)) for p in ids)
    return {**store.delete_rows(ids), R2_OBJECTS: removed}


class EraseOwnerProjectsService(EraseOwnerProjects):
    def __init__(self, store: ProjectDataStore, storage: PrefixStorage) -> None:
        self._store = store
        self._storage = storage

    def busy(self, owner_id: UUID) -> bool:
        return bool(self._store.busy_project_ids(self._store.owned_project_ids(owner_id)))

    def count(self, owner_id: UUID) -> dict[str, int]:
        ids = self._store.owned_project_ids(owner_id)
        return {**self._store.count_rows(ids), R2_OBJECTS: sum(self._storage.count(project_prefix(p)) for p in ids)}

    def erase(self, owner_id: UUID) -> dict[str, int]:
        return _erase(self._store, self._storage, self._store.owned_project_ids(owner_id))


class PruneOldProjectsService(PruneOldProjects):
    def __init__(self, store: ProjectDataStore, storage: PrefixStorage) -> None:
        self._store = store
        self._storage = storage

    def execute(self, cutoff: datetime) -> dict[str, int]:
        ids = self._store.project_ids_created_before(cutoff)
        busy = self._store.busy_project_ids(ids)
        result = _erase(self._store, self._storage, [p for p in ids if p not in busy])
        return {**result, "skipped": len(busy)}
