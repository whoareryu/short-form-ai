"""회원 삭제·프로젝트 정리가 쓰는 R2 접두어 어댑터. boto3 클라이언트를 대역으로 둔다(네트워크 없음)."""

from apps.editing.adapter.outbound.storage.r2_prefix_storage import R2Prefixes


class FakeClient:
    def __init__(self, keys: list[str]) -> None:
        self.keys = keys
        self.deleted: list[list[str]] = []

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        client = self

        class Paginator:
            def paginate(self, Bucket, Prefix):
                hit = [k for k in client.keys if k.startswith(Prefix)]
                return [{"Contents": [{"Key": k} for k in hit[:1000]]}, {"Contents": [{"Key": k} for k in hit[1000:]]},
                        {}]
        return Paginator()

    def delete_objects(self, Bucket, Delete):
        self.deleted.append([o["Key"] for o in Delete["Objects"]])
        return {}


def test_counts_and_deletes_only_the_prefix_in_batches_of_1000():
    keys = [f"projects/a/artifacts/{i}" for i in range(1500)] + ["projects/ab/source", "projects/b/source"]
    client = FakeClient(keys)
    r2 = R2Prefixes(client, "bucket")
    assert r2.count("projects/a/") == 1500
    assert r2.delete("projects/a/") == 1500
    assert [len(batch) for batch in client.deleted] == [1000, 500]
    assert all(k.startswith("projects/a/") for batch in client.deleted for k in batch)
