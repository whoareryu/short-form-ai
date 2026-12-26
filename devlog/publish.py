"""개발 일지 릴스를 인스타그램에 게시한다(Instagram API, 비즈니스용 Facebook 로그인의 시스템 사용자 토큰).

인스타그램 서버가 video_url을 직접 내려받으므로 영상을 R2(devlog/<날짜>.mp4)에 올리고 1시간짜리 서명 GET 주소를 준다.
게시가 끝나거나 실패하면 R2 영상을 지운다. 비밀 값은 devlog/.env(git 무시)에서 읽는다. 토큰은 만료되지 않아 갱신하지 않는다.
설계: docs/design/devlog-shorts.md 8절.
"""

import hashlib
import hmac
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from devlog import ROOT
from devlog.hashtags import CORE

GRAPH = "https://graph.facebook.com"
VERSION = "v27.0"
METRICS = "views,reach,ig_reels_avg_watch_time,reels_skip_rate"
BASIC_METRICS = "views,reach"
ENV_FILE = ROOT / "devlog" / ".env"
LINK_SECONDS = 3600
STATUS_CHECKS, STATUS_EVERY = 5, 60  # 문서 권장: 1분마다, 5분 넘게 묻지 않는다


class PublishError(RuntimeError):
    pass


class MediaGone(PublishError):
    """게시물이 계정에 없다(내렸거나 지웠다). 다시 부르지 않는다."""


def is_gone(res: httpx.Response) -> bool:
    """400 code=100 '... does not exist'. 같은 code=100이어도 지표 이름 오류는 아니다."""
    try:
        err = res.json()["error"]
    except (ValueError, KeyError, TypeError):
        return False
    return (res.status_code == 400 and isinstance(err, dict) and err.get("code") == 100
            and "does not exist" in str(err.get("message", "")))


def graph_error(res: httpx.Response) -> str:
    """Graph 오류 응답에서 error.code와 error.message(200자)만 남긴다. 본문 원문(추적 id·요청 값)은 싣지 않는다."""
    try:
        err = res.json()["error"]
        code, message = err.get("code"), str(err.get("message", ""))[:200]
    except (ValueError, KeyError, TypeError, AttributeError):
        return f"({res.status_code})"
    return f"({res.status_code}) code={code} {message}".rstrip()


@dataclass
class Config:
    r2_endpoint: str
    r2_bucket: str
    r2_access_key: str
    r2_secret_key: str
    ig_user_id: str
    token: str


def load_config(env_file: Path = ENV_FILE) -> Config:
    from runner.config import load_env_file  # worker의 KEY=VALUE 읽기(이미 있는 환경 변수가 이긴다)

    load_env_file(env_file)
    keys = ("R2_ENDPOINT_URL", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "IG_USER_ID", "IG_ACCESS_TOKEN")
    missing = [k for k in keys if not os.environ.get(k)]
    if missing:
        raise PublishError(f"devlog/.env에 {', '.join(missing)}를 채운다")
    return Config(os.environ["R2_ENDPOINT_URL"].rstrip("/"), os.environ["R2_BUCKET"], os.environ["R2_ACCESS_KEY_ID"],
                  os.environ["R2_SECRET_ACCESS_KEY"], os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"])


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def presign_url(method: str, url: str, *, region: str, access_key: str, secret_key: str, expires: int,
                now: datetime) -> str:
    """S3 SigV4 쿼리 서명 주소(본문 서명 없음). R2는 region "auto"."""
    parts = urlsplit(url)
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    scope = f"{day}/{region}/s3/aws4_request"
    query = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{access_key}/{scope}",
             "X-Amz-Date": stamp, "X-Amz-Expires": str(expires), "X-Amz-SignedHeaders": "host"}
    canonical_query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in sorted(query.items()))
    path = quote(parts.path or "/", safe="/")
    request = "\n".join([method, path, canonical_query, f"host:{parts.netloc}", "", "host", "UNSIGNED-PAYLOAD"])
    to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
    key = _hmac(_hmac(_hmac(_hmac(f"AWS4{secret_key}".encode(), day), region), "s3"), "aws4_request")
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"{parts.scheme}://{parts.netloc}{path}?{canonical_query}&X-Amz-Signature={signature}"


def _r2(cfg: Config, method: str, key: str, now: datetime, expires: int = LINK_SECONDS) -> str:
    return presign_url(method, f"{cfg.r2_endpoint}/{cfg.r2_bucket}/{key}", region="auto",
                       access_key=cfg.r2_access_key, secret_key=cfg.r2_secret_key, expires=expires, now=now)


def check_caption(text: str) -> None:
    if CORE not in text:
        raise PublishError("캡션에 고정 해시태그가 없다")


def _get_insights(cfg: Config, client: httpx.Client, media_id: str, metric: str) -> httpx.Response:
    return client.get(f"{GRAPH}/{VERSION}/{media_id}/insights", headers={"Authorization": f"Bearer {cfg.token}"},
                      params={"metric": metric})


def check_token(cfg: Config, client: httpx.Client) -> None:
    """토큰이 아직 유효한지 가장 가벼운 요청(GET /me?fields=id)으로 본다. 실패하면 PublishError(토큰은 넣지 않는다)."""
    res = client.get(f"{GRAPH}/{VERSION}/me", headers={"Authorization": f"Bearer {cfg.token}"}, params={"fields": "id"})
    if res.status_code != 200:
        try:
            reason = str(res.json()["error"]["message"])[:200]
        except (ValueError, KeyError, TypeError):
            reason = ""
        raise PublishError(f"토큰 확인 실패({res.status_code}) {reason}".strip())


def fetch_insights(cfg: Config, client: httpx.Client, media_id: str) -> dict | None:
    """게시물의 조회수·도달·평균 시청 시간·건너뛴 비율. 넓은 요청이 실패하면 views,reach만 다시 부른다.

    값이 아직 없으면(빈 data) 또는 views가 없으면 None. 게시물이 없어졌으면 MediaGone.
    """
    res = _get_insights(cfg, client, media_id, METRICS)
    if res.status_code != 200:
        res = _get_insights(cfg, client, media_id, BASIC_METRICS)
    if res.status_code != 200:
        error = MediaGone if is_gone(res) else PublishError
        raise error(f"인사이트 불러오기 실패{graph_error(res)}")
    found = {}
    for item in res.json().get("data", []):
        values = item.get("values") or [{}]
        value = values[0].get("value")
        if item.get("name") in METRICS.split(",") and isinstance(value, (int, float)) and not isinstance(value, bool):
            found[item["name"]] = value
    return found if "views" in found else None


def publish(out: Path, cfg: Config, client: httpx.Client, sleep: Callable[[float], None] = time.sleep,
            now: datetime | None = None, video: str = "devlog.mp4") -> str | None:
    """out(devlog/out/<날짜>)의 영상(기본 devlog.mp4)과 caption.txt를 릴스로 올린다. 이미 올렸으면 None.

    publishing.json(게시 요청 뒤 결과를 모름)이 남아 있으면 이미 올라갔을 수 있어 멈춘다(사람 확인).
    """
    marker, pending = out / "published.json", out / "publishing.json"
    if marker.exists():
        return None
    if pending.exists():
        raise PublishError(f"{out.name}: 게시 결과를 알 수 없다, 사람 확인 필요(publishing.json)")
    caption = (out / "caption.txt").read_text(encoding="utf-8").strip()
    check_caption(caption)
    now = now or datetime.now(timezone.utc)
    key = f"devlog/{out.name}.mp4"
    put = client.put(_r2(cfg, "PUT", key, now), content=(out / video).read_bytes(),
                     headers={"Content-Type": "video/mp4"})
    if put.status_code != 200:
        raise PublishError(f"R2 올리기 실패({put.status_code})")
    try:
        auth = {"Authorization": f"Bearer {cfg.token}"}
        base = f"{GRAPH}/{VERSION}/{cfg.ig_user_id}"
        made = client.post(f"{base}/media", headers=auth, json={
            "media_type": "REELS", "video_url": _r2(cfg, "GET", key, now), "caption": caption, "share_to_feed": True})
        if made.status_code != 200:
            raise PublishError(f"컨테이너 만들기 실패{graph_error(made)}")
        container = made.json()["id"]
        wait_finished(client, auth, container, sleep)
        # 게시 요청 뒤 무슨 일이 나도 다시 올리지 않게 남긴다. 사람이 확인하고 지운다
        pending.write_text(json.dumps({"container": container, "at": now.isoformat()}) + "\n")
        done = client.post(f"{base}/media_publish", headers=auth, json={"creation_id": container})
        if done.status_code != 200:
            raise PublishError(f"게시 실패{graph_error(done)}")
        media_id = done.json()["id"]
    finally:
        _delete(cfg, client, key, now)
    marker.write_text(json.dumps({"date": out.name, "how": "api", "media_id": media_id,
                                  "at": now.isoformat()}, ensure_ascii=False) + "\n")
    pending.unlink()
    return media_id


def wait_finished(client: httpx.Client, auth: dict, container: str, sleep: Callable[[float], None]) -> None:
    """컨테이너 status_code가 FINISHED가 될 때까지 1분마다 5번 묻는다. 오류·만료·시간 초과면 PublishError."""
    for _ in range(STATUS_CHECKS):
        sleep(STATUS_EVERY)
        res = client.get(f"{GRAPH}/{VERSION}/{container}", headers=auth, params={"fields": "status_code"})
        if res.status_code != 200 or "error" in res.json():
            raise PublishError(f"컨테이너 상태 조회 실패{graph_error(res)}")
        status = res.json().get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise PublishError(f"인스타그램 처리 실패: {status}")
    raise PublishError("5분 안에 인스타그램 처리가 끝나지 않았다")


def _delete(cfg: Config, client: httpx.Client, key: str, now: datetime) -> None:
    """R2 영상 지우기. 실패해도 게시 결과를 잃지 않게 경고만 한다(서명 주소는 1시간 뒤 만료된다)."""
    try:
        res = client.delete(_r2(cfg, "DELETE", key, now))
    except httpx.HTTPError as e:
        print(f"경고: R2 영상 {key}를 지우지 못했다: {e}", file=sys.stderr)
        return
    if res.status_code not in (200, 204):
        print(f"경고: R2 영상 {key}를 지우지 못했다({res.status_code})", file=sys.stderr)
