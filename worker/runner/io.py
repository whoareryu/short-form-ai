"""원본·산출물 주고받기. URL이 file:// 이면 로컬 복사(로컬 한 파일 실행), http(s)면 httpx로 스트리밍한다."""

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import httpx

from runner.jobs import Context, Retryable

_TIMEOUT = httpx.Timeout(30.0, read=300.0)
_CHUNK = 1024 * 1024


def _local_path(url: str) -> Path | None:
    parsed = urlparse(url)
    return Path(url2pathname(unquote(parsed.path))) if parsed.scheme == "file" else None


@contextmanager
def _network_errors(what: str) -> Iterator[None]:
    """연결 오류·5xx는 Retryable, 404는 FileNotFoundError. 그 밖의 4xx(403 등)는 다시 해도 같아 그대로 낸다."""
    try:
        yield
    except httpx.TransportError as e:
        raise Retryable(f"{what} 실패: {e}") from e
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        if code >= 500:
            raise Retryable(f"{what} 실패: {e}") from e
        if code == 404:
            raise FileNotFoundError(f"{what}: 404") from e
        raise


def _download(url: str, dest: Path, transport: httpx.BaseTransport | None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    local = _local_path(url)
    if local is not None:
        shutil.copyfile(local, dest)
        return dest
    with _network_errors("받기"), httpx.Client(transport=transport, timeout=_TIMEOUT, follow_redirects=True) as http:
        with http.stream("GET", url) as resp:
            resp.raise_for_status()
            with dest.open("wb") as f:
                for chunk in resp.iter_bytes(_CHUNK):
                    f.write(chunk)
    return dest


def download_source(ctx: Context, dest: Path, *, transport: httpx.BaseTransport | None = None) -> Path:
    if not ctx.source_url:
        raise ValueError("원본 URL이 없다")
    return _download(ctx.source_url, dest, transport)


def get_artifact(ctx: Context, name: str, dest: Path, *, transport: httpx.BaseTransport | None = None) -> Path:
    return _download(ctx.artifact_urls([], [name])["get"][name], dest, transport)


def put_artifact(ctx: Context, name: str, src: Path, content_type: str, *,
                 transport: httpx.BaseTransport | None = None) -> None:
    url = ctx.artifact_urls([name], [])["put"][name]
    local = _local_path(url)
    if local is not None:
        local.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, local)
        return
    with _network_errors("올리기"), src.open("rb") as f, httpx.Client(transport=transport, timeout=_TIMEOUT) as http:
        http.put(url, content=f, headers={"Content-Type": content_type}).raise_for_status()
