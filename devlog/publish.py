"""개발 일지 릴스를 인스타그램에 게시한다(Instagram API with Instagram Login).

인스타그램 서버가 video_url을 직접 내려받으므로 영상을 R2(devlog/<날짜>.mp4)에 올리고 1시간짜리 서명 GET 주소를 준다.
게시가 끝나거나 실패하면 R2 영상을 지운다. 비밀 값은 devlog/.env(git 무시)에서 읽고, 갱신한 토큰은 token_file에 둔다.
설계: docs/design/devlog-shorts.md 8절.
"""

import hashlib
import hmac
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from devlog import ROOT
from devlog.make import HASHTAGS

GRAPH = "https://graph.instagram.com"
VERSION = "v27.0"
ENV_FILE = ROOT / "devlog" / ".env"
TOKEN_FILE = ROOT / "devlog" / "state" / "instagram-token.json"  # git 무시
REFRESH_AFTER = timedelta(days=7)  # 장기 토큰 60일, 발급 24시간 뒤부터 갱신 가능
LINK_SECONDS = 3600
STATUS_CHECKS, STATUS_EVERY = 5, 60  # 문서 권장: 1분마다, 5분 넘게 묻지 않는다


class PublishError(RuntimeError):
    pass


@dataclass
class Config:
    r2_endpoint: str
    r2_bucket: str
    r2_access_key: str
    r2_secret_key: str
    ig_user_id: str
    token_file: Path
    env_token: str


def load_config(env_file: Path = ENV_FILE, token_file: Path = TOKEN_FILE) -> Config:
    from runner.config import load_env_file  # worker의 KEY=VALUE 읽기(이미 있는 환경 변수가 이긴다)

    load_env_file(env_file)
    keys = ("R2_ENDPOINT_URL", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "IG_USER_ID")
    missing = [k for k in keys if not os.environ.get(k)]
    if missing:
        raise PublishError(f"devlog/.env에 {', '.join(missing)}를 채운다")
    return Config(os.environ["R2_ENDPOINT_URL"].rstrip("/"), os.environ["R2_BUCKET"], os.environ["R2_ACCESS_KEY_ID"],
                  os.environ["R2_SECRET_ACCESS_KEY"], os.environ["IG_USER_ID"], token_file,
                  os.environ.get("IG_ACCESS_TOKEN", ""))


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


def _save_token(cfg: Config, token: str, now: datetime) -> None:
    cfg.token_file.parent.mkdir(parents=True, exist_ok=True)
    cfg.token_file.write_text(json.dumps({"access_token": token, "refreshed_at": now.isoformat()}))
    cfg.token_file.chmod(0o600)


def access_token(cfg: Config, client: httpx.Client, now: datetime) -> str:
    """저장한 장기 토큰. 처음이거나 7일이 지났으면 갱신해 저장한다(갱신이 안 되면 지금 토큰을 쓴다)."""
    if cfg.token_file.exists():
        saved = json.loads(cfg.token_file.read_text())
        token, refreshed = saved["access_token"], datetime.fromisoformat(saved["refreshed_at"])
        if now - refreshed < REFRESH_AFTER:
            return token
    elif cfg.env_token:
        token = cfg.env_token
    else:
        raise PublishError("devlog/.env에 IG_ACCESS_TOKEN(장기 토큰)을 채운다")
    r = client.get(f"{GRAPH}/refresh_access_token", params={"grant_type": "ig_refresh_token", "access_token": token})
    if r.status_code == 200:
        token = r.json()["access_token"]
    elif cfg.token_file.exists():  # 저장한 토큰을 갱신하지 못하면 곧 만료된다
        raise PublishError(f"토큰 갱신 실패({r.status_code}): {r.text[:200]}")
    _save_token(cfg, token, now)
    return token


def check_caption(text: str) -> None:
    if HASHTAGS not in text:
        raise PublishError("캡션에 고정 해시태그가 없다")


def publish(out: Path, cfg: Config, client: httpx.Client, sleep: Callable[[float], None] = time.sleep,
            now: datetime | None = None) -> str | None:
    """out(devlog/out/<날짜>)의 devlog.mp4와 caption.txt를 릴스로 올린다. 이미 올렸으면 None."""
    marker = out / "published.json"
    if marker.exists():
        return None
    caption = (out / "caption.txt").read_text(encoding="utf-8").strip()
    check_caption(caption)
    now = now or datetime.now(timezone.utc)
    key = f"devlog/{out.name}.mp4"
    put = client.put(_r2(cfg, "PUT", key, now), content=(out / "devlog.mp4").read_bytes(),
                     headers={"Content-Type": "video/mp4"})
    if put.status_code != 200:
        raise PublishError(f"R2 올리기 실패({put.status_code})")
    try:
        token = access_token(cfg, client, now)
        auth = {"Authorization": f"Bearer {token}"}
        base = f"{GRAPH}/{VERSION}/{cfg.ig_user_id}"
        made = client.post(f"{base}/media", headers=auth, json={
            "media_type": "REELS", "video_url": _r2(cfg, "GET", key, now), "caption": caption, "share_to_feed": True})
        if made.status_code != 200:
            raise PublishError(f"컨테이너 만들기 실패({made.status_code}): {made.text[:300]}")
        container = made.json()["id"]
        for _ in range(STATUS_CHECKS):
            sleep(STATUS_EVERY)
            status = client.get(f"{GRAPH}/{VERSION}/{container}", headers=auth,
                                params={"fields": "status_code"}).json().get("status_code")
            if status == "FINISHED":
                break
            if status in ("ERROR", "EXPIRED"):
                raise PublishError(f"인스타그램 처리 실패: {status}")
        else:
            raise PublishError("5분 안에 인스타그램 처리가 끝나지 않았다")
        done = client.post(f"{base}/media_publish", headers=auth, json={"creation_id": container})
        if done.status_code != 200:
            raise PublishError(f"게시 실패({done.status_code}): {done.text[:300]}")
        media_id = done.json()["id"]
    finally:
        client.delete(_r2(cfg, "DELETE", key, now))
    marker.write_text(json.dumps({"date": out.name, "how": "api", "media_id": media_id,
                                  "at": now.isoformat()}, ensure_ascii=False) + "\n")
    return media_id
