"""인스타 인사이트 자동 보고: 최근 14일 게시물의 지금 값을 받아 스냅숏으로 두고, 직전 스냅숏 대비 증가분을 파일과 슬랙으로 보고한다.

게시물은 계정의 실제 미디어 목록(GET /<IG_USER_ID>/media)과 우리 게시 기록(posts.json)을 합친다. 사용자가 직접 올린 릴스,
Claude가 올린 카드뉴스처럼 기록에 없는 것도 미디어 종류로 형식을 정해 넣는다. 목록을 받았고 기록이 목록에 없을 때만
내린 것으로 posts.json·published.json에 removed_at을 남기고(그날 보고에 '내림' 한 번, --dry-run은 안 남김) 다음부터 부르지 않는다.

python -m devlog.insights_report [--date YYYY-MM-DD] [--weekly] [--dry-run] [--offline] [--base DIR]
- 매일 09:00(systemd cutpick-devlog-report.timer). 월요일에는 지난 7일 주간 보고를 더한다(--weekly는 늘).
- 스냅숏 devlog/out/insights/<날짜>.json, 보고서 devlog/out/reports/(git 무시).
- 슬랙은 devlog/.env의 SLACK_REPORT_WEBHOOK(없으면 파일만 만들고 경고). --dry-run은 보내지 않고 출력한다.
- 오늘 보고면 devlog/.env의 IG_TOKEN_ISSUED로 토큰 나이를 보고 80일부터 교체 알림을 슬랙 맨 앞과 notify.sh로(devlog.tokenage).
- --offline은 API 대신 3일 뒤 모아 둔 insights.json만 쓰고 스냅숏을 남기지 않는다(보고서 모양 확인용).
토큰과 웹후크 주소는 출력·메시지에 넣지 않는다. 설계: docs/design/devlog-insights-report.md.
"""

import argparse
import json
import os
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

import httpx

from devlog import ROOT, tokenage
from devlog.hashtags import STATE_FILE, _read, _views, load_state
from devlog.publish import (BASIC_METRICS, ENV_FILE, GRAPH, METRICS, VERSION, Config, PublishError, _get_insights,
                            check_token, graph_error, load_config)
from devlog.reelqueue import POSTED, POSTS
from devlog.report import GOAL, NAMES
from devlog.sources import KST

WINDOW = 14
WEEK = 7
REPORT_METRICS = "views,reach,likes,comments,saved,shares,ig_reels_avg_watch_time,reels_skip_rate"
FEED_METRICS = "views,reach,likes,comments,saved,shares"  # 카드뉴스·사진에는 릴스 시청 지표가 없다
MEDIA_FIELDS = "id,media_type,media_product_type,timestamp"
MEDIA_PAGES = 20
KINDS = {**NAMES, "reel": "릴스", "carousel": "카드뉴스", "feed": "사진·영상"}  # 기록에 없는 것은 미디어 종류로
GONE = "내림"
COUNTS = {"views": "조회", "reach": "도달", "likes": "좋아요", "comments": "댓글", "saved": "저장", "shares": "공유"}
WATCH = "ig_reels_avg_watch_time"  # 밀리초, 평균이라 증가분을 빼지 않는다
NO_PERMISSION = "권한 없음"
SLACK_LIMIT = 4000
WEBHOOK_KEY = "SLACK_REPORT_WEBHOOK"
SNAPSHOTS = "insights"
REPORTS = "reports"
STATUS = {"active": "쓰는 중", "waiting": "대기", "retired": "뺌"}
TAG_DIMS = ("hook", "format", "cta")  # 기획 연결 태그(설계 8장)
MIN_TAG_POSTS = 2  # 값 하나에 이만큼 있어야 제안 후보
TAG_SECTION = "## 태그별 성과(기획 연결 게시물)"
PLAN_SECTION = "## 다음 기획 제안(태그, 숫자 규칙)"


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _error(res: httpx.Response) -> str:
    """권한 오류(403, 코드 10, 200~299)는 '권한 없음', 나머지는 상태 코드만 적는다(본문에 주소·토큰이 섞이지 않게)."""
    try:
        code = res.json()["error"].get("code")
    except (ValueError, KeyError, TypeError, AttributeError):
        code = None
    if res.status_code == 403 or code == 10 or (isinstance(code, int) and 200 <= code < 300):
        return NO_PERMISSION
    return f"못 받음({res.status_code})"


def media_metrics(cfg: Config, client: httpx.Client, media_id: str, reel: bool = True) -> dict:
    """넓은 지표부터 부르고, 거절되면 좁힌다(릴스가 아니면 시청 지표를 빼고 시작).
    {"metrics": {...}} 또는 {"error": ...}. 400 code=100 'does not exist'는 권한 부족일 때도 나와 '못 받음'으로 둔다
    (내림 판정은 계정 미디어 목록 대조로만 한다, merge_media)."""
    res = None
    for metric in (REPORT_METRICS, METRICS, BASIC_METRICS) if reel else (FEED_METRICS, BASIC_METRICS):
        try:
            res = _get_insights(cfg, client, media_id, metric)
        except httpx.HTTPError as e:
            return {"error": f"못 받음({type(e).__name__})"}
        if res.status_code == 200:
            found = {}
            for item in res.json().get("data", []):
                value = (item.get("values") or [{}])[0].get("value")
                if _number(value):
                    found[item.get("name")] = value
            return {"metrics": found}
    return {"error": _error(res)}


def account_metrics(cfg: Config, client: httpx.Client) -> dict:
    """팔로워 수와 어제 프로필 방문. 못 받은 칸은 None으로 두고 errors에 까닭을 적는다(실패로 끝내지 않는다)."""
    auth = {"Authorization": f"Bearer {cfg.token}"}
    base = f"{GRAPH}/{VERSION}/{cfg.ig_user_id}"
    out = {"followers_count": None, "profile_views": None, "errors": {}}
    calls = (("followers_count", base, {"fields": "followers_count"}),
             ("profile_views", f"{base}/insights", {"metric": "profile_views", "period": "day",
                                                     "metric_type": "total_value"}))
    for name, url, params in calls:
        try:
            res = client.get(url, headers=auth, params=params)
        except httpx.HTTPError as e:
            out["errors"][name] = f"못 받음({type(e).__name__})"
            continue
        if res.status_code != 200:
            out["errors"][name] = _error(res)
            continue
        body = res.json()
        if name == "followers_count":
            value = body.get("followers_count")
        else:
            item = (body.get("data") or [{}])[0]
            value = (item.get("total_value") or {}).get("value")
            if value is None:
                value = (item.get("values") or [{}])[-1].get("value")
        if _number(value):
            out[name] = value
        else:
            out["errors"][name] = "값 없음"
    return out


def recent_posts(base: Path, day: date) -> list[dict]:
    """posts.json에서 day 포함 최근 14일 개발 일지·전후 비교. 게시 시각(한국 시)은 published.json의 at에서."""
    path = base / POSTS
    records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    start = (day - timedelta(days=WINDOW - 1)).isoformat()
    out = []
    for r in records:
        if r.get("kind") not in NAMES or not r.get("media_id") or not start <= r["date"] <= day.isoformat():
            continue
        folder = base / r["date"] if r["kind"] == "devlog" else base / POSTED / r["date"]
        pub = _read(folder / "published.json") or {}
        hour = datetime.fromisoformat(pub["at"]).astimezone(KST).hour if pub.get("at") else None
        out.append({"media_id": r["media_id"], "date": r["date"], "kind": r["kind"], "source": r.get("source"),
                    "hour": hour, "removed": bool(r.get("removed_at")), "folder": folder,
                    "plan_id": r.get("plan_id"), "tags": r.get("tags")})
    return out


def _kst(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp).astimezone(KST)


def _media_kind(m: dict) -> str:
    if m.get("media_product_type") == "REELS":
        return "reel"
    return "carousel" if m.get("media_type") == "CAROUSEL_ALBUM" else "feed"


def list_media(cfg: Config, client: httpx.Client, since: date) -> list[dict]:
    """계정 미디어(새 것부터)에서 since(한국 날짜) 이후 것. 더 오래된 것이 나오면 다음 쪽을 읽지 않는다.
    실패하면 PublishError(본문·토큰은 넣지 않는다)."""
    auth = {"Authorization": f"Bearer {cfg.token}"}
    url, params = f"{GRAPH}/{VERSION}/{cfg.ig_user_id}/media", {"fields": MEDIA_FIELDS, "limit": 50}
    found = []
    for _ in range(MEDIA_PAGES):
        try:
            res = client.get(url, headers=auth, params=params)
        except httpx.HTTPError as e:
            raise PublishError(f"미디어 목록 읽기 실패({type(e).__name__})") from None
        if res.status_code != 200:
            raise PublishError(f"미디어 목록 읽기 실패{graph_error(res)}")
        try:
            body = res.json()
        except ValueError:
            raise PublishError("미디어 목록 읽기 실패(JSON 아님)") from None
        if not isinstance(body, dict):
            raise PublishError("미디어 목록 읽기 실패(모양이 다름)")
        page = [m for m in body.get("data", []) if m.get("id") and m.get("timestamp")]
        found += [m for m in page if _kst(m["timestamp"]).date() >= since]
        url, params = (body.get("paging") or {}).get("next"), None
        if not url or any(_kst(m["timestamp"]).date() < since for m in page):
            break
    return found


def merge_media(posts: list[dict], media: list[dict] | None, day: date) -> list[dict]:
    """게시 기록(recent_posts)과 계정 미디어 목록을 합친다. 목록을 못 받았으면(None) 기록만 쓴다.
    기록에 있고 목록에 없는(아직 내림 표시가 없는) 게시물은 gone=True·removed=True로 바꾼다."""
    if media is None:
        return posts
    listed = {m["id"]: m for m in media}
    out = []
    for p in posts:
        if p["media_id"] not in listed and not p["removed"]:
            p = {**p, "removed": True, "gone": True}
        out.append(p)
    known = {p["media_id"] for p in posts}
    start = day - timedelta(days=WINDOW - 1)
    for m in sorted(media, key=lambda m: m["timestamp"]):
        at = _kst(m["timestamp"])
        if m["id"] in known or not start <= at.date() <= day:
            continue
        out.append({"media_id": m["id"], "date": at.date().isoformat(), "kind": _media_kind(m), "source": None,
                    "hour": at.hour, "removed": False, "folder": None, "plan_id": None, "tags": None})
    return out


def take(day: date, posts: list[dict], fetch: Callable[[dict], dict], account: Callable[[], dict]) -> dict:
    """그날 스냅숏. 내린 게시물은 부르지 않는다. gone은 merge_media가 목록 대조로 붙인 것만 옮긴다."""
    snap = {"date": day.isoformat(), "posts": {}, "account": account()}
    for p in posts:
        entry = {k: p[k] for k in ("date", "kind", "source", "hour", "removed")}
        entry.update({k: p[k] for k in ("plan_id", "tags", "gone") if p.get(k)})
        if not p["removed"]:
            entry.update(fetch(p))
        snap["posts"][p["media_id"]] = entry
    return snap


def previous(base: Path, day: date) -> dict | None:
    """증가분 기준: day 전 14일 안에서 가장 늦은 스냅숏(꺼져 있던 날이 있어도 이어서 센다)."""
    for back in range(1, WINDOW):
        snap = _read(base / SNAPSHOTS / f"{day - timedelta(days=back)}.json")
        if snap is not None:
            return snap
    return None


def shown(snap: dict, prev: dict | None) -> dict[str, dict]:
    """보고에 올릴 게시물: 내린 게시물은 직전 스냅숏에서 이미 내림이었으면 뺀다('내림'은 한 번만)."""
    before = (prev or {}).get("posts", {})
    return {mid: p for mid, p in snap["posts"].items()
            if not (p["removed"] and before.get(mid, {}).get("removed"))}


def mark_gone(base: Path, snap: dict) -> None:
    """이번에 없어진 것으로 본 게시물(gone)에 removed_at을 남겨 다음부터 부르지 않는다."""
    gone = [mid for mid, p in snap["posts"].items() if p.get("gone")]
    if not gone:
        return
    from devlog.unpublish import mark_removed  # 게시 모듈(post)을 끌어오므로 필요할 때만

    at = datetime.now(KST).isoformat()
    for mid in gone:
        mark_removed(base, mid, at)
    print(f"없어진 게시물 {len(gone)}편을 내림으로 표시했다", file=sys.stderr)


def offline_fetch(post: dict) -> dict:
    ins = _read(post["folder"] / "insights.json")
    if not ins:
        return {"error": "저장된 값 없음"}
    return {"metrics": {k: v for k, v in ins.items() if _number(v)}}


def offline_account() -> dict:
    return {"followers_count": None, "profile_views": None,
            "errors": {"followers_count": "오프라인", "profile_views": "오프라인"}}


def deltas(snap: dict, prev: dict | None) -> dict[str, dict]:
    """전날 스냅숏 대비 증가분. 전날에 없던 게시물은 0부터 센다. 전날 스냅숏이 없으면 빈 값."""
    if not prev:
        return {}
    out = {}
    for mid, p in snap["posts"].items():
        if "metrics" not in p:
            continue
        before = prev["posts"].get(mid)
        if before is None:
            old = {}
        elif "metrics" in before:
            old = before["metrics"]
        else:
            continue
        out[mid] = {k: p["metrics"][k] - old.get(k, 0) for k in COUNTS if k in p["metrics"]}
    return out


def _label(p: dict) -> str:
    text = f"{p['date'][5:]} {KINDS.get(p['kind'], p['kind'])}"
    return f"{text}({p['source']})" if p.get("source") else text


def _cell(p: dict, d: dict | None, key: str) -> str:
    value = p["metrics"].get(key)
    if value is None:
        return "-"
    return f"{value} (+{d[key]})" if d and key in d else str(value)


def _watch(p: dict) -> str:
    ms = p.get("metrics", {}).get(WATCH)
    return "-" if ms is None else f"{ms / 1000:.1f}초"


def _since(prev: dict, day: date) -> str:
    """증가분 기준 날의 이름: 전날이면 '어제', 아니면 'MM-DD 이후'."""
    return "어제" if prev.get("date") == (day - timedelta(days=1)).isoformat() else f"{prev.get('date', '?')[5:]} 이후"


def _summary(snap: dict, prev: dict | None, day: date) -> list[str]:
    posts, d = snap["posts"], deltas(snap, prev)
    live = {mid: p for mid, p in posts.items() if "metrics" in p}
    if d:
        since = _since(prev, day)
        mid = max(d, key=lambda m: d[m].get("views", 0))
        best = (f"가장 많이 늘어난 게시물{'' if since == '어제' else f'({since})'}: {_label(posts[mid])} 조회 +{d[mid].get('views', 0)}"
                f"(누적 {posts[mid]['metrics'].get('views', 0)})")
        parts = []
        for kind, name in KINDS.items():
            mine = [d[m] for m in d if posts[m]["kind"] == kind]
            if mine:
                parts.append(name + " " + " ".join(f"{COUNTS[k]} +{sum(x.get(k, 0) for x in mine)}"
                                                   for k in COUNTS if k != "reach"))
        by_kind = f"형식별 {since} 증가: " + (", ".join(parts) or "없음")
    else:
        top = max(live, key=lambda m: live[m]["metrics"].get("views", 0), default=None)
        why = ("직전 스냅숏이 없어 증가분은 다음 보고부터 보인다" if not prev
               else f"값을 받은 게시물이 없어 증가분이 없다(기준 스냅숏 {prev.get('date', '?')})")
        best = why + (
            f". 누적 조회 1위: {_label(posts[top])} {posts[top]['metrics'].get('views', 0)}" if top else "")
        parts = []
        for kind, name in KINDS.items():
            mine = [p["metrics"].get("views", 0) for p in live.values() if p["kind"] == kind]
            if mine:
                parts.append(f"{name} {len(mine)}편 조회 {sum(mine)}")
        by_kind = "형식별 누적: " + (", ".join(parts) or "없음")
    start = (day - timedelta(days=WEEK - 1)).isoformat()
    views = [p["metrics"]["views"] for p in live.values() if p["date"] >= start and "views" in p["metrics"]]
    if views:
        avg = sum(views) / len(views)
        goal = (f"목표 {GOAL} 대비: 최근 7일 {len(views)}편 평균 조회 {avg:.0f}(목표의 {avg / GOAL * 100:.0f}%), "
                f"넘은 편 {sum(v >= GOAL for v in views)}")
    else:
        goal = f"목표 {GOAL} 대비: 최근 7일 받은 조회수 없음"
    return [best, by_kind, goal, _account_line(snap["account"], (prev or {}).get("account"))]


def _account_line(acc: dict, prev: dict | None) -> str:
    errors = acc.get("errors", {})
    followers = acc.get("followers_count")
    if followers is None:
        f_text = f"팔로워 {errors.get('followers_count', '-')}"
    else:
        old = (prev or {}).get("followers_count")
        f_text = f"팔로워 {followers}" + (f"({followers - old:+d})" if old is not None else "")
    views = acc.get("profile_views")
    v_text = f"프로필 방문 {views}" if views is not None else f"프로필 방문 {errors.get('profile_views', '-')}"
    return f"계정: {f_text}, {v_text}"


def hashtag_lines(base: Path) -> list[str]:
    """해시태그 묶음별 3일 뒤 조회수(교체 판단과 같은 값). 측정이 없으면 빈 목록."""
    views = _views(base)
    if not views and not (base / STATE_FILE).exists():
        return []
    state = load_state(base)
    status = {s: STATUS[k] for k in STATUS for s in state.get(k, [])}
    lines = ["## 해시태그 묶음(게시 3일 뒤 조회수)", "", "| 묶음 | 상태 | 측정 수 | 평균 조회 |", "| --- | --- | --- | --- |"]
    for s in sorted(set(views) | set(state.get("active", []))):
        v = views.get(s, [])
        lines.append(f"| {s} | {status.get(s, '-')} | {len(v)} | {sum(v) / len(v):.0f} |" if v
                     else f"| {s} | {status.get(s, '-')} | 0 | - |")
    return lines + [""]


def _fit(head: list[str], rows: list[str], tail: list[str]) -> str:
    """슬랙 글자 수 안에 들게 표 줄을 뒤에서부터 덜어 낸다."""
    for n in range(len(rows), -1, -1):
        body = rows[:n] + ([f"…외 {len(rows) - n}편"] if n < len(rows) else [])
        text = "\n".join(head + ["```"] + body + ["```"] + tail)
        if len(text) <= SLACK_LIMIT:
            return text
    return "\n".join(head + tail)[:SLACK_LIMIT]


def daily(base: Path, day: date, snap: dict, prev: dict | None) -> tuple[str, str]:
    """(마크다운, 슬랙 글)."""
    lines = _summary(snap, prev, day)
    d = deltas(snap, prev)
    since = _since(prev, day) if prev else "어제"
    md = [f"# 인스타 일일 보고 {day}", "", *[f"- {x}" for x in lines], "",
          f"## 게시물(최근 14일, 누적 (+{since} 증가))", "",
          "| 날짜 | 형식 | 원본 | " + " | ".join(COUNTS.values()) + " | 평균 시청 |",
          "| --- " * (len(COUNTS) + 4) + "|"]
    compact = []
    for mid, p in sorted(shown(snap, prev).items(), key=lambda x: x[1]["date"], reverse=True):
        head = f"| {p['date']} | {KINDS.get(p['kind'], p['kind'])} | {p.get('source') or '-'} |"
        if p["removed"]:
            md.append(head + f" {GONE} |" + " |" * len(COUNTS))
            compact.append(f"{_label(p)} {GONE}")
        elif "metrics" not in p:
            md.append(head + f" {p['error']} |" + " |" * len(COUNTS))
            compact.append(f"{_label(p)} {p['error']}")
        else:
            md.append(head + "".join(f" {_cell(p, d.get(mid), k)} |" for k in COUNTS) + f" {_watch(p)} |")
            compact.append(f"{_label(p)} " + " ".join(f"{COUNTS[k]} {_cell(p, d.get(mid), k)}"
                                                    for k in ("views", "likes", "saved", "shares")))
    md += ["", *hashtag_lines(base)]
    slack = _fit([f"*CutPick 인스타 일일 보고 {day}*", *[f"• {x}" for x in lines]], compact,
                 [f"파일: devlog/out/{REPORTS}/daily-{day}.md"])
    return "\n".join(md).rstrip() + "\n", slack


def week_name(day: date) -> str:
    year, week, _ = (day - timedelta(days=WEEK)).isocalendar()
    return f"{year}-W{week:02d}"


def _avg(values: list) -> float | None:
    return sum(values) / len(values) if values else None


def _fmt(value: float | None, unit: str = "") -> str:
    return "-" if value is None else f"{value:.0f}{unit}"


def weekly(day: date, snap: dict) -> tuple[str, str]:
    """day 앞 7일(day-7 ~ day-1)에 올린 게시물의 지금 누적값을 형식·시각별로 묶는다. 제안은 숫자 규칙으로만."""
    name = week_name(day)
    start, end = (day - timedelta(days=WEEK)).isoformat(), (day - timedelta(days=1)).isoformat()
    posts = [p for p in snap["posts"].values()
             if start <= p["date"] <= end and "metrics" in p and "views" in p["metrics"]]
    md = [f"# 인스타 주간 보고 {name}", "", f"{start} ~ {end}에 올린 게시물의 지금 누적값(내린 것·못 받은 것 제외).", "",
          "## 형식별 평균", "", "| 형식 | 편 | 평균 조회 | 평균 도달 | 평균 좋아요 | 평균 저장 | 평균 공유 | 평균 시청 |",
          "| --- " * 8 + "|"]
    avg_views = {}
    for kind, kname in KINDS.items():
        mine = [p["metrics"] for p in posts if p["kind"] == kind]
        if not mine:
            continue
        avg_views[kind] = (len(mine), _avg([m["views"] for m in mine]))
        cells = [_fmt(_avg([m[k] for m in mine if k in m])) for k in ("views", "reach", "likes", "saved", "shares")]
        watch = _avg([m[WATCH] / 1000 for m in mine if WATCH in m])
        md.append(f"| {kname} | {len(mine)} | " + " | ".join(cells) + f" | {'-' if watch is None else f'{watch:.1f}초'} |")
    md += ["", "## 시각·형식별", "", "| 형식 | 시각 | 편 | 평균 조회 |", "| --- | --- | --- | --- |"]
    groups: dict[tuple, list] = {}
    for p in posts:
        groups.setdefault((p["kind"], p["hour"]), []).append(p["metrics"]["views"])
    for (kind, hour), views in sorted(groups.items(), key=lambda x: (x[0][0], x[0][1] if x[0][1] is not None else -1)):
        md.append(f"| {KINDS[kind]} | {'-' if hour is None else f'{hour}시'} | {len(views)} | {_avg(views):.0f} |")
    tips = _suggest(avg_views)
    md += ["", "## 다음 주 제안(숫자 규칙)", "", *[f"- {t}" for t in tips], ""]
    loop = loop_data(day, snap)
    md += _tag_lines(loop)
    head = [f"*CutPick 인스타 주간 보고 {name}*", f"{start} ~ {end}, {len(posts)}편"]
    head += [f"• {KINDS[k]} {n}편 평균 조회 {v:.0f}" for k, (n, v) in avg_views.items()]
    head += [f"• 제안: {t}" for t in tips]
    picked = [f"{d}={v}" for d, v in loop["suggest"].items() if v]
    head += [f"• 기획 제안(연결 {len(loop['linked'])}편): " + (", ".join(picked) or "보류")]
    return "\n".join(md), "\n".join(head + [f"파일: devlog/out/{REPORTS}/weekly-{name}.md"])[:SLACK_LIMIT]


def _fmt1(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def _linked(p: dict) -> bool:
    tags = p.get("tags")
    return bool(p.get("plan_id")) and isinstance(tags, dict) and all(isinstance(tags.get(k), str) for k in TAG_DIMS)


def loop_data(day: date, snap: dict) -> dict:
    """주간 보고의 기획 연결 부분(설계 8.2). 지난 7일에 올려 조회수를 받은 게시물 중 기획 ID·태그가 붙은 것만 묶는다."""
    start, end = (day - timedelta(days=WEEK)).isoformat(), (day - timedelta(days=1)).isoformat()
    week = [(mid, p) for mid, p in sorted(snap["posts"].items())
            if start <= p["date"] <= end and "metrics" in p and "views" in p["metrics"]]
    linked = [{"media_id": mid, "date": p["date"], "plan_id": p["plan_id"],
               "tags": {k: p["tags"][k] for k in TAG_DIMS}, "views": p["metrics"]["views"],
               "saved": p["metrics"].get("saved"), "shares": p["metrics"].get("shares")}
              for mid, p in week if _linked(p)]
    baseline = median(r["views"] for r in linked) if linked else None
    suggest = {}
    for dim in TAG_DIMS:
        groups: dict[str, list] = {}
        for r in linked:
            groups.setdefault(r["tags"][dim], []).append(r["views"])
        best = max(((median(v), len(v), value) for value, v in groups.items() if len(v) >= MIN_TAG_POSTS), default=None)
        suggest[dim] = best[2] if best and best[0] > baseline else None
    return {"week": week_name(day), "start": start, "end": end, "posts": len(week), "linked": linked,
            "baseline_views": baseline, "suggest": suggest}


def _tag_lines(loop: dict) -> list[str]:
    rows, base = loop["linked"], loop["baseline_views"]
    md = [TAG_SECTION, "", f"이번 주 조회수를 받은 게시물 {loop['posts']}편 중 기획 ID·태그가 붙은 게시물 {len(rows)}편.", "",
          "| 축 | 값 | 편 | 조회 중앙값 | 평균 저장 | 평균 공유 |", "| --- " * 6 + "|"]
    for dim in TAG_DIMS:
        groups: dict[str, list] = {}
        for r in rows:
            groups.setdefault(r["tags"][dim], []).append(r)
        for value, mine in sorted(groups.items(), key=lambda x: -median(r["views"] for r in x[1])):
            cells = [_fmt1(_avg([r[k] for r in mine if _number(r[k])])) for k in ("saved", "shares")]
            md.append(f"| {dim} | {value} | {len(mine)} | {median(r['views'] for r in mine):.0f} | " + " | ".join(cells) + " |")
    if not rows:
        md.append("| - | 연결된 게시물이 없다 | 0 | - | - | - |")
    md += ["", PLAN_SECTION, ""]
    for dim in TAG_DIMS:
        value = loop["suggest"][dim]
        if value:
            v = median(r["views"] for r in rows if r["tags"][dim] == value)
            md.append(f"- {dim}: **{value}**(조회 중앙값 {v:.0f}, 연결 게시물 전체 중앙값 {base:.0f}). 다음 주 기획 입력으로 쓴다.")
        elif not rows:
            md.append(f"- {dim}: 보류(연결된 게시물이 없다)")
        else:
            md.append(f"- {dim}: 보류({MIN_TAG_POSTS}편 이상인 값 중 전체 중앙값 {base:.0f}보다 조회 중앙값이 높은 값이 없다)")
    return md + [""]


def _suggest(avg_views: dict[str, tuple[int, float]]) -> list[str]:
    if not avg_views:
        return ["이번 주에 받은 조회수가 없어 제안하지 않는다."]
    tips = []
    if len(avg_views) == 2 and all(n >= 2 for n, _ in avg_views.values()):
        (hi, (_, hv)), (lo, (_, lv)) = sorted(avg_views.items(), key=lambda x: -x[1][1])
        if lv > 0 and hv / lv >= 1.5:
            tips.append(f"{KINDS[hi]}가 {KINDS[lo]}보다 평균 조회 {hv / lv:.1f}배. 다음 주에는 {KINDS[hi]} 비중을 늘려 볼 만하다.")
        else:
            tips.append("두 형식의 평균 조회 차이가 1.5배 안이라 지금 비율을 그대로 둔다.")
    kind, (_, best) = max(avg_views.items(), key=lambda x: x[1][1])
    if best >= GOAL:
        tips.append(f"{KINDS[kind]} 평균이 목표 {GOAL}을 넘었다. 같은 형식을 유지한다.")
    else:
        tips.append(f"가장 나은 형식({KINDS[kind]}) 평균도 목표 {GOAL}의 {best / GOAL * 100:.0f}%다.")
    return tips


def write_reports(base: Path, day: date, snap: dict, prev: dict | None, force_weekly: bool) -> list[str]:
    """보고서 파일을 쓰고 슬랙에 보낼 글 목록을 돌려준다. 월요일에는 주간 보고를 더한다."""
    out = base / REPORTS
    out.mkdir(parents=True, exist_ok=True)
    md, text = daily(base, day, snap, prev)
    (out / f"daily-{day}.md").write_text(md, encoding="utf-8")
    texts = [text]
    if force_weekly or day.weekday() == 0:
        md, text = weekly(day, snap)
        (out / f"weekly-{week_name(day)}.md").write_text(md, encoding="utf-8")
        (out / f"weekly-{week_name(day)}.json").write_text(
            json.dumps(loop_data(day, snap), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        texts.append(text)
    return texts


def deliver(texts: list[str], url: str | None, dry_run: bool, client: httpx.Client | None = None) -> None:
    """슬랙 Incoming Webhook으로 보낸다. 주소는 오류 글에 넣지 않는다."""
    if dry_run:
        for t in texts:
            print(t, end="\n\n")
        return
    if not url:
        print(f"경고: devlog/.env에 {WEBHOOK_KEY}가 없어 슬랙에 보내지 않았다(보고서 파일만 만들었다)", file=sys.stderr)
        return
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        for t in texts:
            try:
                res = client.post(url, json={"text": t})
            except httpx.HTTPError as e:
                raise PublishError(f"슬랙 보내기 실패({type(e).__name__})") from None
            if res.status_code != 200:
                raise PublishError(f"슬랙 보내기 실패({res.status_code})")
    finally:
        if own:
            client.close()


def _webhook(env_file: Path = ENV_FILE) -> str | None:
    from runner.config import load_env_file  # 이미 있는 환경 변수가 이긴다

    load_env_file(env_file)
    return os.environ.get(WEBHOOK_KEY) or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="인스타 인사이트 일일·주간 보고")
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--weekly", action="store_true", help="월요일이 아니어도 주간 보고를 만든다")
    parser.add_argument("--dry-run", action="store_true", help="슬랙에 보내지 않고 출력한다")
    parser.add_argument("--offline", action="store_true", help="API 대신 저장된 insights.json만 쓴다(스냅숏 안 남김)")
    parser.add_argument("--base", type=Path, default=ROOT / "devlog" / "out")
    args = parser.parse_args(argv)
    today = datetime.now(KST).date()
    day, base = args.date or today, args.base
    path = base / SNAPSHOTS / f"{day}.json"
    prev = None
    if args.offline:
        snap = take(day, recent_posts(base, day), offline_fetch, offline_account)
    elif day != today:  # 지난 날은 남은 스냅숏으로 다시 쓴다(지금 값을 그날 값으로 남기지 않는다)
        snap = _read(path)
        if snap is None:
            print(f"{day} 스냅숏이 없다: {path}", file=sys.stderr)
            return 1
    else:
        cfg = load_config()
        with httpx.Client(timeout=60) as client:
            check_token(cfg, client)  # 실패하면 끝낸다(systemd OnFailure가 알린다)
            try:
                media = list_media(cfg, client, day - timedelta(days=WINDOW - 1))
            except PublishError as e:  # 목록을 못 받아도 게시 기록으로 보고는 낸다
                print(f"경고: {e}. 게시 기록(posts.json)에 있는 게시물만 본다", file=sys.stderr)
                media = None
            posts = merge_media(recent_posts(base, day), media, day)
            snap = take(day, posts, lambda p: media_metrics(cfg, client, p["media_id"],
                                                            reel=p["kind"] not in ("carousel", "feed")),
                        lambda: account_metrics(cfg, client))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not args.dry_run:  # 확인 실행은 기록(posts.json·published.json)을 바꾸지 않는다
            mark_gone(base, snap)
    if not args.offline:
        prev = previous(base, day)
    texts = write_reports(base, day, snap, prev, args.weekly)
    print(f"보고서: {base / REPORTS}")
    if not args.offline and day == today:  # 토큰 발급일 확인(80일부터 교체 알림, devlog.tokenage). env는 load_config가 읽었다
        from devlog.daily import _notify

        if token_text := tokenage.check(base, day, _notify, args.dry_run):
            texts.insert(0, token_text)
    deliver(texts, None if args.dry_run else _webhook(), args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
