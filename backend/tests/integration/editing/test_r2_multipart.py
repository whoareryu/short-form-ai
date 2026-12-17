"""R2 나눠 올리기(S3 멀티파트) 어댑터 테스트. 네트워크 없이 Stubber와 서명 계산만 본다."""

from urllib.parse import parse_qs, urlparse

import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber

from apps.editing.adapter.outbound.storage.r2_object_storage import (
    R2ObjectStorage,
    UnconfiguredObjectStorage,
    create_r2_client,
)
from apps.editing.domain.errors import InvalidUpload, StorageUnavailable

KEY = "projects/1/source"


def _storage():
    client = create_r2_client("https://acc.r2.cloudflarestorage.com", "key-id", "secret")
    return client, R2ObjectStorage(client, "bucket")


def test_start_multipart_returns_upload_id_with_content_type():
    client, storage = _storage()
    with Stubber(client) as stub:
        stub.add_response("create_multipart_upload", {"UploadId": "u1"},
                          {"Bucket": "bucket", "Key": KEY, "ContentType": "video/mp4"})
        assert storage.start_multipart(KEY, content_type="video/mp4") == "u1"


def test_presigned_part_url_binds_upload_part_and_length():
    _, storage = _storage()
    url = urlparse(storage.presign_upload_part(KEY, "u1", 3, content_length=100, expires_seconds=60))
    query = parse_qs(url.query)
    assert url.path == f"/bucket/{KEY}"
    assert query["uploadId"] == ["u1"] and query["partNumber"] == ["3"]
    assert query["X-Amz-Expires"] == ["60"]
    assert "content-length" in query["X-Amz-SignedHeaders"][0].split(";")


def test_complete_sends_parts_in_order():
    client, storage = _storage()
    params = {"Bucket": "bucket", "Key": KEY, "UploadId": "u1",
              "MultipartUpload": {"Parts": [{"PartNumber": 1, "ETag": '"a"'}, {"PartNumber": 2, "ETag": '"b"'}]}}
    with Stubber(client) as stub:
        stub.add_response("complete_multipart_upload", {}, params)
        storage.complete_multipart(KEY, "u1", [(1, '"a"'), (2, '"b"')])


def test_complete_ignores_finished_upload_and_maps_errors():
    client, storage = _storage()
    with Stubber(client) as stub:
        stub.add_client_error("complete_multipart_upload", "NoSuchUpload", http_status_code=404)
        stub.add_client_error("complete_multipart_upload", "InvalidPart", http_status_code=400)
        stub.add_client_error("complete_multipart_upload", "InternalError", http_status_code=500)
        storage.complete_multipart(KEY, "u1", [(1, '"a"')])  # 이미 합쳤거나 취소: 결과는 head로 확인한다
        with pytest.raises(InvalidUpload):
            storage.complete_multipart(KEY, "u1", [(1, '"a"')])
        with pytest.raises(StorageUnavailable):
            storage.complete_multipart(KEY, "u1", [(1, '"a"')])


def test_abort_ignores_missing_upload():
    client, storage = _storage()
    params = {"Bucket": "bucket", "Key": KEY, "UploadId": "u1"}
    with Stubber(client) as stub:
        stub.add_response("abort_multipart_upload", {}, params)
        stub.add_client_error("abort_multipart_upload", "NoSuchUpload", http_status_code=404)
        storage.abort_multipart(KEY, "u1")
        storage.abort_multipart(KEY, "u1")


def test_multipart_connection_failure_is_storage_unavailable():
    class Unreachable:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise EndpointConnectionError(endpoint_url="https://acc.r2.cloudflarestorage.com")
            return fail

    storage = R2ObjectStorage(Unreachable(), "bucket")
    with pytest.raises(StorageUnavailable):
        storage.start_multipart(KEY, content_type="video/mp4")
    with pytest.raises(StorageUnavailable):
        storage.complete_multipart(KEY, "u1", [(1, '"a"')])
    with pytest.raises(StorageUnavailable):
        storage.abort_multipart(KEY, "u1")
    with pytest.raises(StorageUnavailable):
        storage.presign_upload_part(KEY, "u1", 1, content_length=1, expires_seconds=60)


def test_unconfigured_storage_fails_multipart_with_storage_unavailable():
    storage = UnconfiguredObjectStorage()
    with pytest.raises(StorageUnavailable):
        storage.start_multipart(KEY, content_type="video/mp4")
    with pytest.raises(StorageUnavailable):
        storage.abort_multipart(KEY, "u1")


def test_complete_uses_separate_long_timeout_client_without_retries():
    """합치기는 큰 파일에서 오래 걸린다. 다른 호출(15초, 재시도 2번)과 따로, Cloudflare 응답 제한(약 100초) 안에서 기다린다."""
    client = create_r2_client("https://acc.r2.cloudflarestorage.com", "key-id", "secret")
    slow = create_r2_client("https://acc.r2.cloudflarestorage.com", "key-id", "secret", read_timeout=80, max_retries=0)
    assert (slow.meta.config.read_timeout, slow.meta.config.retries["total_max_attempts"]) == (80, 1)
    storage = R2ObjectStorage(client, "bucket", complete_client=slow)
    with Stubber(slow) as stub:
        stub.add_response("complete_multipart_upload", {})
        storage.complete_multipart(KEY, "u1", [(1, '"a"')])
        stub.assert_no_pending_responses()


def test_multipart_storage_dependency_requires_both_ports():
    from apps.editing.dependencies.editing_dependencies import get_multipart_storage

    storage = UnconfiguredObjectStorage()
    assert get_multipart_storage(storage) is storage

    class OnlyObjectStorage:
        pass

    with pytest.raises(TypeError):
        get_multipart_storage(OnlyObjectStorage())
