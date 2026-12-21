"""R2 접두어 아래 객체를 세고 지운다."""

from typing import Any, NoReturn

from apps.editing.app.ports.output.prefix_storage import PrefixStorage
from apps.editing.domain.errors import StorageUnavailable


class R2Prefixes(PrefixStorage):
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def _keys(self, prefix: str) -> list[str]:
        pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket, Prefix=prefix)
        return [o["Key"] for page in pages for o in page.get("Contents", [])]

    def count(self, prefix: str) -> int:
        return len(self._keys(prefix))

    def delete(self, prefix: str) -> int:
        keys = self._keys(prefix)
        for i in range(0, len(keys), 1000):  # delete_objects는 한 번에 1000개까지
            batch = [{"Key": k} for k in keys[i:i + 1000]]
            response = self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": batch, "Quiet": True})
            if response.get("Errors"):
                raise StorageUnavailable(f"R2 객체 삭제 실패: {response['Errors'][:3]}")
        return len(keys)


class UnconfiguredPrefixes(PrefixStorage):
    """R2 설정이 비었을 때 쓴다. 지울 프로젝트가 있을 때만 실패한다."""

    def _fail(self) -> NoReturn:
        raise StorageUnavailable("R2 설정이 비어 있다")

    def count(self, prefix: str) -> int:
        self._fail()

    def delete(self, prefix: str) -> int:
        self._fail()
