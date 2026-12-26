"""원본·산출물 주고받기. URL이 file:// 이면 로컬 복사(로컬 한 파일 실행), http(s)면 httpx로 스트리밍한다.

원격 루프(Context.remote)는 https와 허용한 저장소 호스트만 받는다. file://은 로컬 한 파일 실행(runner.local)에서만 연다.
"""

import os
import shutil
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import httpx

from runner.jobs import Context, Retryable
from runner.redact import redact_urls

_TIMEOUT = httpx.Timeout(30.0, read=300.0)
_CHUNK = 1024 * 1024
# 백엔드 presigned URL 호스트(R2 S3 엔드포인트, 경로 방식·가상 호스트 방식 모두). 더할 호스트는 CUTPICK_STORAGE_HOSTS
DEFAULT_STORAGE_HOSTS = ("*.r2.cloudflarestorage.com",)
# 받기 상한. 백엔드 업로드 상한(max_upload_bytes 5 GiB)보다 넉넉히. 바꾸려면 CUTPICK_DOWNLOAD_MAX_BYTES
DEFAULT_MAX_DOWNLOAD_BYTES = 8 * 1024**3


class UnsafeUrl(ValueError):
    """원격 작업이 받은 URL이 https가 아니거나 허용한 저장소 호스트가 아니다. 다시 해도 같아 재시도하지 않는다."""


class TooLarge(ValueError):
    """받을 파일이 상한을 넘는다."""


def storage_hosts(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    env = os.environ if env is None else env
    extra = (h.strip().lower() for h in env.get("CUTPICK_STORAGE_HOSTS", "").split(","))
    return DEFAULT_STORAGE_HOSTS + tuple(h for h in extra if h)


def max_download_bytes(env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    return int(env.get("CUTPICK_DOWNLOAD_MAX_BYTES") or DEFAULT_MAX_DOWNLOAD_BYTES)


def _host_allowed(host: str, patterns: tuple[str, ...]) -> bool:
    """`*.example.com`은 그 아래 호스트(example.com 자신은 아님), 그 밖은 같은 호스트만."""
    for pattern in patterns:
        if pattern.startswith("*."):
            if host.endswith(pattern[1:]) and len(host) > len(pattern) - 1:
                return True
        elif host == pattern:
            return True
    return False


def check_remote_url(url: str | httpx.URL) -> None:
    parsed = urlparse(str(url))
    if parsed.scheme != "https":
        raise UnsafeUrl(f"원격 작업은 https URL만 받는다(받은 형식: {parsed.scheme or '없음'})")
    host = (parsed.hostname or "").lower()
    if not host or not _host_allowed(host, storage_hosts()):
        raise UnsafeUrl(f"허용하지 않은 저장소 호스트: {host or '없음'}(CUTPICK_STORAGE_HOSTS)")


def _check_request(request: httpx.Request) -> None:
    check_remote_url(request.url)  # 리다이렉트로 가는 요청마다 다시 본다


def _local_path(url: str) -> Path | None:
    parsed = urlparse(url)
    return Path(url2pathname(unquote(parsed.path))) if parsed.scheme == "file" else None


@contextmanager
def _network_errors(what: str) -> Iterator[None]:
    """연결 오류·5xx는 Retryable, 404는 FileNotFoundError. 그 밖의 4xx(403 등)는 다시 해도 같아 그대로 낸다.

    httpx 오류 문구에는 서명 주소가 들어 있어 쿼리를 지운다(그대로 내는 4xx는 루프가 fail 보고 전에 지운다)."""
    try:
        yield
    except httpx.TransportError as e:
        raise Retryable(redact_urls(f"{what} 실패: {e}")) from e
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        if code >= 500:
            raise Retryable(redact_urls(f"{what} 실패: {e}")) from e
        if code == 404:
            raise FileNotFoundError(f"{what}: 404") from e
        raise


def _download(url: str, dest: Path, transport: httpx.BaseTransport | None, remote: bool) -> Path:
    if remote:
        check_remote_url(url)
    dest.parent.mkdir(parents=True, exist_ok=True)
    local = _local_path(url)
    if local is not None:
        shutil.copyfile(local, dest)
        return dest
    limit = max_download_bytes()
    hooks = {"request": [_check_request]} if remote else {}
    try:
        with _network_errors("받기"), httpx.Client(transport=transport, timeout=_TIMEOUT, follow_redirects=True,
                                                   event_hooks=hooks) as http:
            with http.stream("GET", url) as resp:
                resp.raise_for_status()
                length = resp.headers.get("content-length")
                if length and length.isdigit() and int(length) > limit:
                    raise TooLarge(f"받을 파일이 상한({limit}바이트)보다 크다: {length}바이트")
                got = 0
                with dest.open("wb") as f:
                    for chunk in resp.iter_bytes(_CHUNK):
                        got += len(chunk)
                        if got > limit:
                            raise TooLarge(f"받을 파일이 상한({limit}바이트)을 넘었다")
                        f.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest


def download_source(ctx: Context, dest: Path, *, transport: httpx.BaseTransport | None = None) -> Path:
    if not ctx.source_url:
        raise ValueError("원본 URL이 없다")
    return _download(ctx.source_url, dest, transport, ctx.remote)


def get_artifact(ctx: Context, name: str, dest: Path, *, transport: httpx.BaseTransport | None = None) -> Path:
    return _download(ctx.artifact_urls([], [name])["get"][name], dest, transport, ctx.remote)


def put_artifact(ctx: Context, name: str, src: Path, content_type: str, *,
                 transport: httpx.BaseTransport | None = None) -> None:
    url = ctx.artifact_urls([name], [])["put"][name]
    if ctx.remote:
        check_remote_url(url)
    local = _local_path(url)
    if local is not None:
        local.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, local)
        return
    with _network_errors("올리기"), src.open("rb") as f, httpx.Client(transport=transport, timeout=_TIMEOUT) as http:
        http.put(url, content=f, headers={"Content-Type": content_type}).raise_for_status()
