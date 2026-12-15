"""중복 릴스 찾기와 내리기. python -m devlog.unpublish [--list] | --delete MEDIA_ID [...] [--yes]

--list(기본): 계정의 릴스를 읽어 중복 후보를 묶어 보여 준다(가장 먼저 올린 것을 남기자고 제안). 아무것도 지우지 않는다.
--delete: 지정한 id만 지운다. --yes가 없으면 무엇을 지울지만 출력한다. 지운 뒤 posts.json과 published.json에 removed_at을 남긴다.
삭제는 DELETE /<IG_MEDIA_ID>(Instagram API, Facebook 로그인)이고 토큰에 instagram_manage_contents 권한이 필요하다.
토큰과 계정 id는 publish.load_config(devlog/.env)로 읽는다.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

from devlog import ROOT
from devlog.post import POSTS, _read, _write
from devlog.publish import GRAPH, VERSION, Config, PublishError, load_config

FIELDS = "id,caption,timestamp,permalink,media_product_type"
MAX_PAGES = 50
PERMISSION_HINT = "토큰에 instagram_manage_contents 권한이 필요하다(권한을 넣어 토큰을 새로 받는다: docs/design/devlog-shorts.md 8절)"


def _fail(what: str, res: httpx.Response) -> PublishError:
    """오류 응답을 PublishError로. 권한 부족(코드 10, 200~299)이면 권한 안내를 붙인다. 토큰은 넣지 않는다."""
    try:
        err = res.json()["error"]
        code, message = err.get("code"), str(err.get("message", ""))[:200]
    except (ValueError, KeyError, TypeError, AttributeError):
        code, message = None, res.text[:200]
    text = f"{what} 실패({res.status_code}) {message}".strip()
    if code == 10 or (isinstance(code, int) and 200 <= code <= 299):
        text += f"\n{PERMISSION_HINT}"
    return PublishError(text)


def list_reels(cfg: Config, client: httpx.Client) -> list[dict]:
    """계정의 릴스(media_product_type=REELS)를 올린 시각 순으로. 다음 쪽(paging.next)을 따라간다."""
    auth = {"Authorization": f"Bearer {cfg.token}"}
    url, params, found = f"{GRAPH}/{VERSION}/{cfg.ig_user_id}/media", {"fields": FIELDS, "limit": 100}, []
    for _ in range(MAX_PAGES):
        res = client.get(url, headers=auth, params=params)
        if res.status_code != 200:
            raise _fail("미디어 목록 읽기", res)
        body = res.json()
        found += [m for m in body.get("data", []) if m.get("media_product_type") == "REELS"]
        url, params = (body.get("paging") or {}).get("next"), None
        if not url:
            break
    return sorted(found, key=lambda m: m.get("timestamp", ""))


def _first_line(caption: str | None) -> str:
    return next((line.strip() for line in (caption or "").splitlines() if line.strip()), "")


def duplicates(records: list[dict], reels: list[dict]) -> list[dict]:
    """중복 후보 묶음: posts.json에서 같은 kind+source가 여러 번(지운 항목 제외), 그리고 캡션 첫 줄이 같은 릴스.

    묶음마다 {"why", "keep", "drop"}(media_id). 가장 먼저 올린 것을 남긴다.
    """
    groups: dict[tuple, list[str]] = {}
    for r in sorted((r for r in records if r.get("source") and not r.get("removed_at")), key=lambda r: r["date"]):
        groups.setdefault(("기록", r["kind"], r["source"]), []).append(r["media_id"])
    for m in reels:
        line = _first_line(m.get("caption"))
        if line:
            groups.setdefault(("캡션", line), []).append(m["id"])
    found = []
    for key, ids in groups.items():
        if len(ids) > 1:
            why = f"posts.json 같은 {key[1]}+source {key[2]}" if key[0] == "기록" else f"캡션 첫 줄 같음: {key[1]}"
            found.append({"why": why, "keep": ids[0], "drop": ids[1:]})
    return found


def show(records: list[dict], reels: list[dict]) -> None:
    recorded = {r["media_id"]: r for r in records}
    print(f"계정 릴스 {len(reels)}편")
    for m in reels:
        rec = recorded.get(m["id"])
        note = f"{rec['kind']} {rec.get('source') or ''}".strip() if rec else "posts.json 기록 없음"
        print(f"- {m['id']} {m.get('timestamp', '')} [{note}] {_first_line(m.get('caption'))} {m.get('permalink', '')}")
    groups = duplicates(records, reels)
    if not groups:
        print("중복 후보 없음")
        return
    print("\n중복 후보(제안만, 지우지 않았다):")
    for g in groups:
        print(f"- {g['why']}\n  남김: {g['keep']}\n  내림 제안: {' '.join(g['drop'])}")
    drop = sorted({i for g in groups for i in g["drop"]})
    print(f"\n지우려면(확인 뒤): python -m devlog.unpublish --delete {' '.join(drop)} --yes")


def delete_media(cfg: Config, client: httpx.Client, media_id: str) -> None:
    res = client.delete(f"{GRAPH}/{VERSION}/{media_id}", headers={"Authorization": f"Bearer {cfg.token}"})
    if res.status_code != 200 or not res.json().get("success"):
        raise _fail(f"{media_id} 지우기", res)


def mark_removed(base: Path, media_id: str, at: str) -> list[Path]:
    """posts.json 항목과 published.json(날짜·대기열·전후 비교 폴더)에 removed_at을 남긴다. 고친 파일을 돌려준다."""
    changed = []
    records = _read(base)
    if any(r.get("media_id") == media_id for r in records):
        _write(base, [{**r, "removed_at": at} if r.get("media_id") == media_id else r for r in records])
        changed.append(base / POSTS)
    for marker in sorted(base.rglob("published.json")):
        try:
            rec = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("media_id") == media_id:
            marker.write_text(json.dumps({**rec, "removed_at": at}, ensure_ascii=False) + "\n", encoding="utf-8")
            changed.append(marker)
    return changed


def run(argv: list[str] | None, base: Path, cfg: Config | None = None, client: httpx.Client | None = None,
        now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description="중복 릴스를 찾고(--list) 지정한 릴스를 내린다(--delete ... --yes)")
    parser.add_argument("--list", action="store_true", help="중복 후보 보기(기본, 지우지 않는다)")
    parser.add_argument("--delete", nargs="+", metavar="MEDIA_ID", help="지울 미디어 id")
    parser.add_argument("--yes", action="store_true", help="정말 지운다(없으면 무엇을 지울지만 출력)")
    args = parser.parse_args(argv)
    records = _read(base)
    if args.delete and not args.yes:
        recorded = {r["media_id"]: r for r in records}
        for media_id in args.delete:
            rec = recorded.get(media_id)
            print(f"지울 것: {media_id} " + (f"({rec['date']} {rec['kind']} {rec.get('source') or ''})".strip()
                                             if rec else "(posts.json 기록 없음)"))
        print("--yes를 붙여야 지운다. 지금은 아무것도 지우지 않았다")
        return 0
    try:
        cfg = cfg or load_config()
        own = client is None
        client = client or httpx.Client(timeout=60)
        try:
            if not args.delete:
                show(records, list_reels(cfg, client))
                return 0
            failed = 0
            at = (now or datetime.now(timezone.utc)).isoformat()
            for media_id in args.delete:
                try:
                    delete_media(cfg, client, media_id)
                except (PublishError, httpx.HTTPError) as e:
                    print(f"지우기 실패: {e}", file=sys.stderr)
                    failed += 1
                    continue
                changed = mark_removed(base, media_id, at)
                print(f"지움: {media_id}" + (f" (기록: {', '.join(str(p.relative_to(base)) for p in changed)})"
                                            if changed else " (기록에 없음)"))
            return 1 if failed else 0
        finally:
            if own:
                client.close()
    except (PublishError, httpx.HTTPError) as e:
        print(f"실패: {e}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    return run(argv, ROOT / "devlog" / "out")


if __name__ == "__main__":
    raise SystemExit(main())
