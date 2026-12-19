"""카드뉴스(캐러셀)를 인스타그램에 게시한다. python -m devlog.carousel <폴더> <세트 번호> [--dry-run]

폴더 형태: cards/<세트>/slide-NN.{png,mp4}, captions/cards-<세트>.txt. 같은 번호에 mp4가 있으면 동영상 장, 없으면 png.
릴스 게시(publish.py)와 같은 길이다: R2에 올리고 1시간짜리 서명 GET 주소 → 자식 컨테이너(is_carousel_item) →
동영상 자식 FINISHED 대기 → CAROUSEL 부모 → 대기 → media_publish → R2 정리. 토큰은 로그·오류에 넣지 않는다.
인스타그램 게시 API는 이미지로 JPEG만 받으므로 png는 올리기 직전에 JPEG(품질 95)로 바꾼다.
게시 표시(published.json·publishing.json)는 cards/<세트>/에 남긴다.
"""

import argparse
import io
import json
import re
import sys
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import httpx

from devlog.publish import (GRAPH, VERSION, Config, PublishError, _delete, _r2, check_caption, load_config,
                            wait_finished)

MIN_SLIDES, MAX_SLIDES = 2, 10
CAPTION_START, CAPTION_END = "[게시 캡션]", "[댓글 키워드와 DM 문안]"
SLIDE = re.compile(r"slide-(\d+)\.(png|mp4)")


def slides(folder: Path, set_no: str) -> list[Path]:
    """cards/<세트>/의 장을 번호 순서로. 같은 번호는 mp4가 png보다 먼저. 장 수가 2~10이 아니면 PublishError."""
    found: dict[int, Path] = {}
    for path in (folder / "cards" / set_no).iterdir():
        m = SLIDE.fullmatch(path.name)
        if m and (int(m[1]) not in found or m[2] == "mp4"):
            found[int(m[1])] = path
    picked = [found[n] for n in sorted(found)]
    if not MIN_SLIDES <= len(picked) <= MAX_SLIDES:
        raise PublishError(f"카드 {set_no}: 장 수 {len(picked)}, {MIN_SLIDES}~{MAX_SLIDES}장이어야 한다")
    return picked


def caption(folder: Path, set_no: str) -> str:
    """captions/cards-<세트>.txt에서 [게시 캡션] 다음 줄부터 [댓글 키워드와 DM 문안] 앞까지."""
    lines = (folder / "captions" / f"cards-{set_no}.txt").read_text(encoding="utf-8").splitlines()
    try:
        start = [line.strip() for line in lines].index(CAPTION_START) + 1
        end = [line.strip() for line in lines].index(CAPTION_END, start)
    except ValueError:
        raise PublishError(f"cards-{set_no}.txt에 {CAPTION_START}·{CAPTION_END} 줄이 없다") from None
    text = "\n".join(lines[start:end]).strip()
    if not text:
        raise PublishError(f"cards-{set_no}.txt의 게시 캡션이 비었다")
    return text


def _jpeg(png: Path) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    with Image.open(png) as im:
        im.convert("RGB").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def publish_carousel(folder: Path, set_no: str, cfg: Config, client: httpx.Client,
                     sleep: Callable[[float], None] = time.sleep, now: datetime | None = None) -> str | None:
    """카드 한 세트를 캐러셀로 올리고 미디어 id를 돌려준다. 이미 올렸으면 None.

    publishing.json(게시 요청 뒤 결과를 모름)이 남아 있으면 이미 올라갔을 수 있어 멈춘다(사람 확인).
    """
    cards = folder / "cards" / set_no
    marker, pending = cards / "published.json", cards / "publishing.json"
    if marker.exists():
        return None
    if pending.exists():
        raise PublishError(f"카드 {set_no}: 게시 결과를 알 수 없다, 사람 확인 필요(publishing.json)")
    text = caption(folder, set_no)
    check_caption(text)
    picked = slides(folder, set_no)
    now = now or datetime.now(timezone.utc)
    prefix = f"devlog/carousel/{folder.name}-{set_no}"
    uploaded: list[str] = []
    try:
        auth = {"Authorization": f"Bearer {cfg.token}"}
        base = f"{GRAPH}/{VERSION}/{cfg.ig_user_id}"
        children: list[tuple[str, bool]] = []
        for path in picked:
            video = path.suffix == ".mp4"
            key = f"{prefix}/{path.stem}.{'mp4' if video else 'jpg'}"
            body = path.read_bytes() if video else _jpeg(path)
            put = client.put(_r2(cfg, "PUT", key, now), content=body,
                             headers={"Content-Type": "video/mp4" if video else "image/jpeg"})
            if put.status_code != 200:
                raise PublishError(f"R2 올리기 실패({put.status_code}): {path.name}")
            uploaded.append(key)
            url = _r2(cfg, "GET", key, now)
            item = {"media_type": "VIDEO", "video_url": url} if video else {"image_url": url}
            made = client.post(f"{base}/media", headers=auth, json={**item, "is_carousel_item": True})
            if made.status_code != 200:
                raise PublishError(f"{path.name} 자식 컨테이너 만들기 실패({made.status_code}): {made.text[:300]}")
            children.append((made.json()["id"], video))
        for child, video in children:
            if video:
                wait_finished(client, auth, child, sleep)
        made = client.post(f"{base}/media", headers=auth, json={
            "media_type": "CAROUSEL", "children": ",".join(c for c, _ in children), "caption": text})
        if made.status_code != 200:
            raise PublishError(f"캐러셀 컨테이너 만들기 실패({made.status_code}): {made.text[:300]}")
        container = made.json()["id"]
        wait_finished(client, auth, container, sleep)
        # 게시 요청 뒤 무슨 일이 나도 다시 올리지 않게 남긴다. 사람이 확인하고 지운다
        pending.write_text(json.dumps({"container": container, "at": now.isoformat()}) + "\n")
        done = client.post(f"{base}/media_publish", headers=auth, json={"creation_id": container})
        if done.status_code != 200:
            raise PublishError(f"게시 실패({done.status_code}): {done.text[:300]}")
        media_id = done.json()["id"]
    finally:
        for key in uploaded:
            _delete(cfg, client, key, now)
    marker.write_text(json.dumps({"folder": folder.name, "set": set_no, "how": "api", "media_id": media_id,
                                  "slides": [p.name for p in picked], "at": now.isoformat()},
                                 ensure_ascii=False) + "\n")
    pending.unlink()
    return media_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="카드뉴스 한 세트를 인스타그램 캐러셀로 올린다")
    parser.add_argument("folder", type=Path, help="cards/와 captions/가 있는 폴더")
    parser.add_argument("set", help="세트 번호(예: 1 또는 01)")
    parser.add_argument("--dry-run", action="store_true", help="올릴 장과 캡션만 보이고 게시하지 않는다")
    args = parser.parse_args(argv)
    set_no = args.set.zfill(2)
    try:
        if args.dry_run:
            text = caption(args.folder, set_no)
            for path in slides(args.folder, set_no):
                print(f"{path.name}\t{'VIDEO' if path.suffix == '.mp4' else 'IMAGE(JPEG로 바꿈)'}")
            print(text)
            check_caption(text)
            return 0
        with httpx.Client(timeout=120) as client:
            media_id = publish_carousel(args.folder, set_no, load_config(), client)
    except (PublishError, OSError, httpx.HTTPError) as e:
        print(f"실패: {e}", file=sys.stderr)
        return 1
    print("이미 올렸다(published.json)" if media_id is None else f"게시: {media_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
