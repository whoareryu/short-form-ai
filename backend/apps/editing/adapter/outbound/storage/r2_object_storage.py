"""Cloudflare R2 객체 저장소 구현."""

from typing import Any, NoReturn

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from apps.editing.app.ports.output.object_storage import ObjectStorage
from apps.editing.domain.errors import StorageUnavailable

_NOT_FOUND = {"404", "NoSuchKey", "NotFound"}

# complete·업로드 완료는 DB 행 잠금을 잡은 채 head를 부른다. 기본값(60초+60초, 재시도)이면 R2가 느릴 때
# 커넥션 풀이 마른다. 재시도 2번이면 최악 3 × (5 + 15)초에 대기 시간이 더해진다
_CLIENT_CONFIG = Config(
    signature_version="s3v4",
    connect_timeout=5,
    read_timeout=15,
    retries={"max_attempts": 2, "mode": "standard"},
)


def create_r2_client(endpoint_url: str, access_key_id: str, secret_access_key: str) -> Any:
    """R2용 boto3 S3 클라이언트."""
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name="auto",
        config=_CLIENT_CONFIG,
    )


class R2ObjectStorage(ObjectStorage):
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def presign_put(self, key: str, *, content_type: str | None, content_length: int | None,
                    expires_seconds: int) -> str:
        params: dict[str, Any] = {"Bucket": self._bucket, "Key": key}
        if content_type:
            params["ContentType"] = content_type
        if content_length is not None:
            params["ContentLength"] = content_length
        return self._presign("put_object", params, expires_seconds)

    def presign_get(self, key: str, *, expires_seconds: int, download_filename: str | None = None) -> str:
        params: dict[str, Any] = {"Bucket": self._bucket, "Key": key}
        if download_filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{download_filename}"'
        return self._presign("get_object", params, expires_seconds)

    def _presign(self, operation: str, params: dict, expires_seconds: int) -> str:
        # 서명은 로컬 계산이지만 설정·자격 증명 오류는 저장소 장애로 알린다(503, heartbeat는 source_url null)
        try:
            return self._client.generate_presigned_url(operation, Params=params, ExpiresIn=expires_seconds)
        except (ClientError, BotoCoreError) as error:
            raise StorageUnavailable("저장소 URL을 만들 수 없다") from error

    def head(self, key: str) -> int | None:
        try:
            response = self._client.head_object(Bucket=self._bucket, Key=key)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            if code in _NOT_FOUND:
                return None
            raise StorageUnavailable(f"저장소 오류: {code}") from error
        except BotoCoreError as error:
            raise StorageUnavailable("저장소에 연결할 수 없다") from error
        return response["ContentLength"]


class UnconfiguredObjectStorage(ObjectStorage):
    """R2 설정이 비었을 때 쓴다. 저장소가 실제로 필요할 때만 503이 되게 한다."""

    def _fail(self) -> NoReturn:
        raise StorageUnavailable("R2 설정이 비어 있다")

    def presign_put(self, key: str, *, content_type: str | None, content_length: int | None,
                    expires_seconds: int) -> str:
        self._fail()

    def presign_get(self, key: str, *, expires_seconds: int, download_filename: str | None = None) -> str:
        self._fail()

    def head(self, key: str) -> int | None:
        self._fail()
