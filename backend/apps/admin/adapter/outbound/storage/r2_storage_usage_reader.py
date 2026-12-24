"""R2 버킷 사용량. 객체 목록을 끝까지 넘겨 세므로 무겁다: 캐시(기본 5분)하고 쪽 수에 상한을 둔다.

목록 호출은 R2 Class A 작업이라 무료 한도(월 100만 회)를 쓴다. 1,000개마다 한 번이다.
"""

from collections import defaultdict
from collections.abc import Callable
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from apps.admin.adapter.outbound.cache.ttl_cache import TtlCache
from apps.admin.app.dtos.resource_dtos import PrefixUsage, StorageUsage
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.storage_usage_reader import StorageUsageReader
from apps.admin.domain.errors import ResourceUnavailable

MAX_PAGES = 200  # 1,000개씩 20만 개까지 센다. 넘으면 truncated
TOP_PREFIXES = 5
ROOT = "(루트)"  # 첫 / 앞 접두사가 없는 객체


class R2StorageUsageReader(StorageUsageReader):
    def __init__(self, client_factory: Callable[[], Any] | None, bucket: str, clock: Clock,
                 cache: TtlCache[StorageUsage], max_pages: int = MAX_PAGES) -> None:
        """client_factory가 None이면 R2 설정이 없는 것이다."""
        self._client_factory = client_factory
        self._bucket = bucket
        self._clock = clock
        self._cache = cache
        self._max_pages = max_pages

    def usage(self) -> StorageUsage:
        if self._client_factory is None or not self._bucket:
            raise ResourceUnavailable("R2 설정(R2_ENDPOINT_URL·R2_BUCKET·접근 키)이 없다")
        return self._cache.get(self._measure)

    def _measure(self) -> StorageUsage:
        try:
            return self._list(self._client_factory())  # type: ignore[misc]  usage()가 None을 걸렀다
        except ClientError as e:
            raise ResourceUnavailable(f"R2 오류: {e.response.get('Error', {}).get('Code', '알 수 없음')}") from None
        except BotoCoreError as e:
            raise ResourceUnavailable(f"R2에 연결할 수 없다({type(e).__name__})") from None

    def _list(self, client: Any) -> StorageUsage:
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        params: dict[str, Any] = {"Bucket": self._bucket, "MaxKeys": 1000}
        truncated = False
        for page_no in range(self._max_pages):
            page = client.list_objects_v2(**params)
            for obj in page.get("Contents", []):
                key = obj["Key"]
                prefix = key.split("/", 1)[0] + "/" if "/" in key else ROOT
                counts[prefix][0] += 1
                counts[prefix][1] += int(obj["Size"])
            if not page.get("IsTruncated"):
                break
            params["ContinuationToken"] = page["NextContinuationToken"]
            truncated = page_no == self._max_pages - 1
        top = sorted(counts.items(), key=lambda kv: (-kv[1][1], kv[0]))[:TOP_PREFIXES]
        return StorageUsage(
            objects=sum(c[0] for c in counts.values()), bytes=sum(c[1] for c in counts.values()),
            top_prefixes=[PrefixUsage(prefix=p, objects=n, bytes=b) for p, (n, b) in top],
            truncated=truncated, measured_at=self._clock.now(),
        )
