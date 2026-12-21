"""R2 backups/db/ 아래에서 30일 지난 DB 백업을 지운다.

매일 도는 DB 백업(backup_db.sh)이 업로드 뒤에 운영 백엔드 컨테이너 안에서 부른다: python -m scripts.prune_r2_backups
버킷 수명 주기 규칙(setup_r2_bucket.py의 expire-db-backups)이 적용돼 있어도 같은 기준이라 겹쳐도 괜찮다.
지운 키와 남긴 수를 찍고, 지우다 실패한 것이 있으면 종료 코드 1로 끝난다.
"""

import sys
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

PREFIX = "backups/db/"
KEEP_DAYS = 30


def expired_keys(objects: Iterable[dict], now: datetime, days: int = KEEP_DAYS) -> list[str]:
    """LastModified가 now - days보다 이른 backups/db/ 키. 경계(딱 days일)는 남긴다."""
    cutoff = now - timedelta(days=days)
    return sorted(o["Key"] for o in objects if o["Key"].startswith(PREFIX) and o["LastModified"] < cutoff)


def list_objects(client: Any, bucket: str) -> list[dict]:
    objects: list[dict] = []
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX):
        objects.extend(page.get("Contents", []))
    return objects


def run(client: Any, bucket: str, now: datetime) -> int:
    objects = list_objects(client, bucket)
    old = expired_keys(objects, now)
    failed = False
    for key in old:
        try:
            client.delete_object(Bucket=bucket, Key=key)
            print(f"R2 지움: {key}")
        except Exception as e:  # noqa: BLE001  나머지를 계속 지우고 종료 코드로 알린다
            failed = True
            print(f"R2 지우기 실패: {key} {e!r}", file=sys.stderr)
    print(f"R2 백업: {len(objects) - len(old)}개 남김({KEEP_DAYS}일 넘은 {len(old)}개 정리)")
    return 1 if failed else 0


def main() -> None:
    from apps.editing.adapter.outbound.storage.r2_object_storage import create_r2_client
    from core.matrix.grid_keymaker_secret_manager import get_settings

    s = get_settings()
    client = create_r2_client(s.r2_endpoint_url, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
    sys.exit(run(client, s.r2_bucket, datetime.now(UTC)))


if __name__ == "__main__":
    main()
