"""산출물 주고받기 테스트. file:// 은 로컬 복사, http(s)는 httpx.MockTransport로 확인한다."""

import httpx
import pytest

from runner import io
from runner.jobs import Context, Job, Retryable


def make_ctx(source_url=None, urls=None) -> Context:
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1, payload={}, source_url=source_url)
    return Context(job=job, artifact_urls=lambda put, get: urls(put, get))


def test_download_source_copies_file_url(tmp_path):
    src = tmp_path / "a.mp4"
    src.write_bytes(b"video-bytes")
    dest = tmp_path / "out" / "source.mp4"
    got = io.download_source(make_ctx(source_url=src.as_uri()), dest)
    assert got == dest and dest.read_bytes() == b"video-bytes"


def test_put_and_get_artifact_file_urls(tmp_path):
    store = tmp_path / "store" / "x.json"
    urls = lambda put, get: {"put": {n: store.as_uri() for n in put}, "get": {n: store.as_uri() for n in get}}  # noqa: E731
    ctx = make_ctx(urls=urls)
    src = tmp_path / "in.json"
    src.write_text("{}")
    io.put_artifact(ctx, "x.json", src, "application/json")
    got = io.get_artifact(ctx, "x.json", tmp_path / "back.json")
    assert got.read_text() == "{}"


def test_put_artifact_http_uses_put_with_content_type(tmp_path):
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(method=req.method, ctype=req.headers["content-type"], body=req.read())
        return httpx.Response(200)

    ctx = make_ctx(urls=lambda put, get: {"put": {"clip.mp4": "https://r2.test/clip"}, "get": {}})
    src = tmp_path / "clip.mp4"
    src.write_bytes(b"abc")
    io.put_artifact(ctx, "clip.mp4", src, "video/mp4", transport=httpx.MockTransport(handler))
    assert seen == {"method": "PUT", "ctype": "video/mp4", "body": b"abc"}


def test_download_source_http_streams(tmp_path):
    ctx = make_ctx(source_url="https://r2.test/src")
    got = io.download_source(ctx, tmp_path / "s.mp4",
                             transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"zz")))
    assert got.read_bytes() == b"zz"


def _http_ctx():
    return make_ctx(source_url="https://r2.test/src",
                    urls=lambda put, get: {"put": {n: "https://r2.test/put" for n in put},
                                           "get": {n: "https://r2.test/get" for n in get}})


def _boom(req):
    raise httpx.ConnectError("끊김")


def _calls(ctx, tmp_path):
    src = tmp_path / "in.bin"
    src.write_bytes(b"x")
    return {
        "download": lambda t: io.download_source(ctx, tmp_path / "d.bin", transport=t),
        "get": lambda t: io.get_artifact(ctx, "a.json", tmp_path / "g.bin", transport=t),
        "put": lambda t: io.put_artifact(ctx, "a.json", src, "application/json", transport=t),
    }


@pytest.mark.parametrize("op", ["download", "get", "put"])
@pytest.mark.parametrize("transport", [httpx.MockTransport(lambda r: httpx.Response(503)),
                                       httpx.MockTransport(_boom)], ids=["503", "connect"])
def test_transient_network_errors_are_retryable(tmp_path, op, transport):
    with pytest.raises(Retryable):
        _calls(_http_ctx(), tmp_path)[op](transport)


@pytest.mark.parametrize("op", ["download", "get", "put"])
def test_404_is_file_not_found_and_403_stays_http_error(tmp_path, op):
    calls = _calls(_http_ctx(), tmp_path)
    with pytest.raises(FileNotFoundError):
        calls[op](httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(httpx.HTTPStatusError):
        calls[op](httpx.MockTransport(lambda r: httpx.Response(403)))


# --- 원격 루프(Context.remote): https와 허용 저장소 호스트만, 리다이렉트도 같은 허용 호스트로만, 받기 상한 ---

R2 = "https://acct123.r2.cloudflarestorage.com/cutpick/projects/p1/source?X-Amz-Signature=abc"


def remote_ctx(source_url=None, urls=None) -> Context:
    job = Job(job_id="j1", project_id="p1", kind="render", attempt=1, payload={}, source_url=source_url)
    return Context(job=job, artifact_urls=lambda put, get: urls(put, get), remote=True)


def _ok(req):
    return httpx.Response(200, content=b"ok")


@pytest.mark.parametrize("url", [
    R2,
    "https://cutpick.acct123.r2.cloudflarestorage.com/projects/p1/source?X-Amz-Signature=abc",  # 가상 호스트 방식
    "https://acct123.eu.r2.cloudflarestorage.com/cutpick/x",  # 관할 구역 엔드포인트
])
def test_remote_accepts_r2_https(tmp_path, url):
    got = io.download_source(remote_ctx(source_url=url), tmp_path / "s", transport=httpx.MockTransport(_ok))
    assert got.read_bytes() == b"ok"


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://acct123.r2.cloudflarestorage.com/cutpick/x",
    "https://evil.example/x",
    "https://r2.cloudflarestorage.com.evil.example/x",
    "https://r2.cloudflarestorage.com/x",  # 접미사 자체(계정 없는 호스트)는 아니다
    "https://169.254.169.254/latest/meta-data",
])
def test_remote_rejects_file_http_and_other_hosts(tmp_path, url):
    calls = []
    with pytest.raises(io.UnsafeUrl):
        io.download_source(remote_ctx(source_url=url), tmp_path / "s",
                           transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200)))
    assert calls == [] and not (tmp_path / "s").exists()


def test_remote_rejects_file_url_for_artifacts(tmp_path):
    store = tmp_path / "store.json"
    store.write_text("{}")
    ctx = remote_ctx(urls=lambda put, get: {"put": {n: store.as_uri() for n in put},
                                             "get": {n: store.as_uri() for n in get}})
    with pytest.raises(io.UnsafeUrl):
        io.get_artifact(ctx, "a.json", tmp_path / "g.json")
    src = tmp_path / "in.json"
    src.write_text('{"x": 1}')
    with pytest.raises(io.UnsafeUrl):
        io.put_artifact(ctx, "a.json", src, "application/json")
    assert store.read_text() == "{}"


def test_remote_put_rejects_other_host(tmp_path):
    ctx = remote_ctx(urls=lambda put, get: {"put": {n: "https://evil.example/put" for n in put}, "get": {}})
    src = tmp_path / "in.bin"
    src.write_bytes(b"x")
    with pytest.raises(io.UnsafeUrl):
        io.put_artifact(ctx, "a.bin", src, "video/mp4", transport=httpx.MockTransport(lambda r: httpx.Response(200)))


def test_remote_extra_hosts_from_env(tmp_path, monkeypatch):
    url = "https://media.cutpick.test/x"
    with pytest.raises(io.UnsafeUrl):
        io.download_source(remote_ctx(source_url=url), tmp_path / "a", transport=httpx.MockTransport(_ok))
    monkeypatch.setenv("CUTPICK_STORAGE_HOSTS", "media.cutpick.test, *.cdn.test")
    assert io.download_source(remote_ctx(source_url=url), tmp_path / "a",
                              transport=httpx.MockTransport(_ok)).read_bytes() == b"ok"
    assert io.download_source(remote_ctx(source_url="https://a.cdn.test/x"), tmp_path / "b",
                              transport=httpx.MockTransport(_ok)).read_bytes() == b"ok"


def _redirect_to(location):
    def handler(req):
        if req.url.path == "/cutpick/first":
            return httpx.Response(302, headers={"Location": location})
        return httpx.Response(200, content=b"moved")
    return httpx.MockTransport(handler)


def test_remote_redirect_to_allowed_host_is_followed(tmp_path):
    ctx = remote_ctx(source_url="https://acct.r2.cloudflarestorage.com/cutpick/first")
    got = io.download_source(ctx, tmp_path / "s",
                             transport=_redirect_to("https://other.r2.cloudflarestorage.com/cutpick/second"))
    assert got.read_bytes() == b"moved"


@pytest.mark.parametrize("location", ["https://evil.example/x", "http://acct.r2.cloudflarestorage.com/cutpick/x"])
def test_remote_redirect_to_other_host_is_refused(tmp_path, location):
    ctx = remote_ctx(source_url="https://acct.r2.cloudflarestorage.com/cutpick/first")
    with pytest.raises(io.UnsafeUrl):
        io.download_source(ctx, tmp_path / "s", transport=_redirect_to(location))
    assert not (tmp_path / "s").exists()


def test_download_over_content_length_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CUTPICK_DOWNLOAD_MAX_BYTES", "4")
    t = httpx.MockTransport(lambda r: httpx.Response(200, content=b"12345"))
    with pytest.raises(io.TooLarge):
        io.download_source(remote_ctx(source_url=R2), tmp_path / "s", transport=t)
    assert not (tmp_path / "s").exists()


def test_download_over_limit_while_streaming_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CUTPICK_DOWNLOAD_MAX_BYTES", "4")

    def handler(req):  # 길이 머리글 없이 흘려 보낸다
        return httpx.Response(200, stream=httpx.ByteStream(b"12345"), headers={"Transfer-Encoding": "chunked"})
    with pytest.raises(io.TooLarge):
        io.download_source(remote_ctx(source_url=R2), tmp_path / "s", transport=httpx.MockTransport(handler))
    assert not (tmp_path / "s").exists()


def test_default_download_limit_is_above_backend_upload_limit():
    assert io.max_download_bytes({}) > 5 * 1024**3  # 백엔드 max_upload_bytes 기본 5 GiB


def test_retryable_error_text_drops_signed_query(tmp_path):
    with pytest.raises(Retryable) as e:
        io.download_source(remote_ctx(source_url=R2), tmp_path / "s",
                           transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    assert "X-Amz" not in str(e.value) and "abc" not in str(e.value)
