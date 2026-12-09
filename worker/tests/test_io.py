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
