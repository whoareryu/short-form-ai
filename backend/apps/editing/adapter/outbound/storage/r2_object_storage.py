"""Cloudflare R2 객체 저장소 구현."""

from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from apps.editing.app.ports.output.object_storage import ObjectStorage

_NOT_FOUND = {"404", "NoSuchKey", "NotFound"}


def create_r2_client(endpoint_url: str, access_key_id: str, secret_access_key: str) -> Any:
    """R2용 boto3 S3 클라이언트."""
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        region_name="auto",
        config=Config(signature_version="s3v4"),
    )


class R2ObjectStorage(ObjectStorage):
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def presign_put(self, key: str, *, content_type: str | None, content_length: int | None,
                    expires_seconds: int) -> str:
        params = {"Bucket": self._bucket, "Key": key}
        if content_type:
            params["ContentType"] = content_type
        if content_length is not None:
            params["ContentLength"] = content_length
        return self._client.generate_presigned_url("put_object", Params=params, ExpiresIn=expires_seconds)

    def presign_get(self, key: str, *, expires_seconds: int) -> str:
        return self._client.generate_presigned_url(
            "get_object", Params={"Bucket": self._bucket, "Key": key}, ExpiresIn=expires_seconds
        )

    def head(self, key: str) -> int | None:
        try:
            response = self._client.head_object(Bucket=self._bucket, Key=key)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in _NOT_FOUND:
                return None
            raise
        return response["ContentLength"]
