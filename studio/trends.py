"""트렌드 수집(로드맵 1A): YouTube Data API v3 인기·짧은 영상 메타데이터와 NAVER API HUB 쇼핑인사이트 분야별 추세.

공식 API만 부른다(스크래핑·영상 내려받기 없음). 결과는 git 밖 studio/data/*.jsonl에 id로 중복 없이 합친다.

    worker/.venv/bin/python -m studio.trends [--youtube] [--naver] [--dry-run] [--category 코드=이름 ...]

둘 다 빼면 둘 다 모은다. 키는 studio/.env(YOUTUBE_API_KEY, NAVER_API_HUB_KEY_ID, NAVER_API_HUB_KEY)에서 읽고
출력·오류·기록 어디에도 넣지 않는다.

YouTube 할당(2026-12-15 https://developers.google.com/youtube/v3/determine_quota_cost 확인)
- videos.list·channels.list는 1단위, 기본 10,000단위/일. search.list는 따로 하루 100회 버킷이고 회당 1이라고 적혀 있다.
- 예전 문서는 search.list를 100단위로 셌다. 어느 쪽이든 넘지 않게 search.list를 100단위로 보수적으로 세어
  하루 상한 DAILY_UNIT_CAP(8000) 하나로 막는다(search.list는 많아야 80회). 할당은 태평양 시각 자정에 초기화된다.
- 호출마다 studio/data/quota.jsonl에 한 줄을 남긴다(harness/checks/trend_check.py가 날짜별로 더한다).

원자료 보관(로드맵 Q6): YouTube API 개발자 정책 III.E.4는 인증 없는 API 데이터(통계 포함)를 30일 넘게 두지 말고
지우거나 새로 받으라고 한다. 그래서 합칠 때 fetched_at이 30일 지난 YouTube 행은 버린다. 네이버 쪽 보관 기한은 확인 필요.
"""

import argparse
import json
import os
import re
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from studio import ROOT

ENV_FILE = ROOT / "studio" / ".env"
DATA = ROOT / "studio" / "data"
YOUTUBE_FILE, NAVER_FILE, QUOTA_FILE = "youtube_trends.jsonl", "naver_shopping.jsonl", "quota.jsonl"
KST = ZoneInfo("Asia/Seoul")
PT = ZoneInfo("America/Los_Angeles")  # YouTube 할당이 초기화되는 시간대

YT_API = "https://www.googleapis.com/youtube/v3"
QUOTA_COST = {"videos.list": 1, "channels.list": 1, "search.list": 100}  # search.list는 보수적으로(위 설명)
DAILY_UNIT_CAP = 8000  # 로드맵 quota_units_per_day 기준. 기본 할당 10,000 안
RETENTION_DAYS = 30  # YouTube API 개발자 정책 III.E.4
CHART_PAGES = 4  # mostPopular 50개씩
SEARCH_DAYS = 30
SEARCH_PAGES = 2
# 커머스 숏폼을 찾는 검색어. 최근 30일·짧은 영상·조회수 순으로 묻는다
SEARCH_QUERIES = ("리뷰", "언박싱", "추천템", "하울", "비교", "꿀템", "내돈내산", "신상", "쇼핑", "다이소",
                  "올리브영", "편의점 신상", "주방템", "자취템", "화장품 추천", "가전 추천")

NAVER_URL = "https://naverapihub.apigw.ntruss.com/shopping/v1/categories"
NAVER_DAYS = 365  # 주 단위 12개월
# 분야 코드는 문서(https://api.ncloud-docs.com/docs/naver-api-hub-shopping-insight-categories) 예시로 확인한 것만 둔다.
# 다른 분야는 네이버쇼핑에서 분야를 골랐을 때 주소의 cat_id 값이 코드다(문서 설명). 확인한 뒤 여기에 더하거나 --category로 준다.
NAVER_CATEGORIES = {"50000000": "패션의류", "50000002": "화장품/미용"}

Clock = Callable[[], datetime]


class TrendError(RuntimeError):
    pass


class QuotaStop(Exception):
    """다음 호출이 하루 상한을 넘기므로 멈춘다."""


def _now() -> datetime:
    return datetime.now(KST)


def scrub(text: str, secrets: Iterable[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def merge_jsonl(path: Path, records: list[dict], keep: Callable[[dict], bool] = lambda r: True) -> int:
    """기존 행 중 keep을 통과한 것과 새 행을 id로 합친다(같은 id는 새 행이 이긴다). 쓴 행 수를 돌려준다."""
    rows = {r["id"]: r for r in read_jsonl(path) if keep(r)}
    rows.update({r["id"]: r for r in records})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()), encoding="utf-8")
    tmp.replace(path)
    return len(rows)


class Quota:
    """YouTube 호출 기록과 하루(태평양 시각) 상한."""

    def __init__(self, log: Path, cap: int = DAILY_UNIT_CAP, clock: Clock = _now):
        self.log, self.cap, self.clock = log, cap, clock

    def used(self) -> int:
        day = self.clock().astimezone(PT).date().isoformat()
        return sum(r["units"] for r in read_jsonl(self.log) if r.get("pt_date") == day)

    def check(self, method: str) -> None:
        if self.used() + QUOTA_COST[method] > self.cap:
            raise QuotaStop(method)

    def record(self, method: str, status: int | str) -> None:
        now = self.clock()
        row = {"at": now.isoformat(timespec="seconds"), "pt_date": now.astimezone(PT).date().isoformat(),
               "method": method, "units": QUOTA_COST[method], "status": status}
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def yt_get(client: httpx.Client, key: str, quota: Quota, method: str, params: dict) -> dict:
    """상한을 먼저 보고 부른 뒤 기록한다. 오류 글에는 키가 들어가지 않는다(주소를 싣지 않고 한 번 더 지운다)."""
    quota.check(method)
    status: int | str = "error"
    try:
        r = client.get(f"{YT_API}/{method.split('.')[0]}", params=params | {"key": key})
        status = r.status_code
    except httpx.HTTPError as e:
        raise TrendError(f"YouTube {method} 요청 실패: {type(e).__name__}") from None
    finally:
        quota.record(method, status)
    if r.status_code != 200:
        try:
            reason = r.json()["error"]["errors"][0]["reason"]
        except (ValueError, KeyError, IndexError, TypeError):
            reason = ""
        raise TrendError(scrub(f"YouTube {method} 응답 {r.status_code} {reason}".strip(), [key]))
    return r.json()


_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def duration_seconds(text: str) -> int | None:
    """ISO 8601 길이(PT1M5S)를 초로. 못 읽으면 None."""
    m = _DURATION.match(text or "")
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _int(value) -> int | None:
    return int(value) if value is not None else None


def video_record(v: dict, subs: dict[str, int | None], via: str, fetched_at: str) -> dict:
    sn, st = v.get("snippet", {}), v.get("statistics", {})
    return {
        "source": "youtube", "id": v["id"], "fetched_at": fetched_at, "via": via,
        "title": sn.get("title"), "description": sn.get("description"), "yt_tags": sn.get("tags", []),
        "duration_s": duration_seconds(v.get("contentDetails", {}).get("duration", "")),
        "views": _int(st.get("viewCount")), "likes": _int(st.get("likeCount")), "comments": _int(st.get("commentCount")),
        "channel_id": sn.get("channelId"), "channel_title": sn.get("channelTitle"),
        "channel_subs": subs.get(sn.get("channelId")),
        "published_at": sn.get("publishedAt"), "category": sn.get("categoryId"),
    }


def _chunks(items: list[str], n: int = 50) -> Iterable[list[str]]:
    for i in range(0, len(items), n):
        yield items[i:i + n]


def collect_youtube(client: httpx.Client, key: str, quota: Quota, clock: Clock = _now) -> tuple[list[dict], bool]:
    """인기 차트 → 최근 30일 짧은 영상 검색 → 상세 → 채널 구독자. (기록, 상한으로 멈췄는지)."""
    detail = "snippet,contentDetails,statistics"
    videos: dict[str, dict] = {}
    via: dict[str, str] = {}
    found: list[str] = []
    subs: dict[str, int | None] = {}
    stopped = False
    try:
        token = None
        for _ in range(CHART_PAGES):
            data = yt_get(client, key, quota, "videos.list",
                          {"part": detail, "chart": "mostPopular", "regionCode": "KR", "maxResults": 50}
                          | ({"pageToken": token} if token else {}))
            for v in data.get("items", []):
                videos[v["id"]] = v
                via.setdefault(v["id"], "chart:KR")
            token = data.get("nextPageToken")
            if not token:
                break
        after = (clock() - timedelta(days=SEARCH_DAYS)).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        for q in SEARCH_QUERIES:
            token = None
            for _ in range(SEARCH_PAGES):
                data = yt_get(client, key, quota, "search.list",
                              {"part": "id", "q": q, "type": "video", "videoDuration": "short", "publishedAfter": after,
                               "regionCode": "KR", "relevanceLanguage": "ko", "order": "viewCount", "maxResults": 50}
                              | ({"pageToken": token} if token else {}))
                for it in data.get("items", []):
                    vid = it.get("id", {}).get("videoId")
                    if vid and vid not in via:
                        via[vid] = f"search:{q}"
                        found.append(vid)
                token = data.get("nextPageToken")
                if not token:
                    break
        for ids in _chunks([v for v in found if v not in videos]):
            for v in yt_get(client, key, quota, "videos.list", {"part": detail, "id": ",".join(ids)}).get("items", []):
                videos[v["id"]] = v
        channels = sorted({v.get("snippet", {}).get("channelId") for v in videos.values()} - {None})
        for ids in _chunks(channels):
            for c in yt_get(client, key, quota, "channels.list", {"part": "statistics", "id": ",".join(ids)}).get("items", []):
                st = c.get("statistics", {})
                subs[c["id"]] = None if st.get("hiddenSubscriberCount") else _int(st.get("subscriberCount"))
    except QuotaStop as e:
        stopped = True
        print(f"YouTube 하루 상한 {quota.cap}단위에 닿기 전에 멈춤(다음 호출 {e}). 지금까지 받은 것만 쓴다")
    fetched_at = clock().isoformat(timespec="seconds")
    return [video_record(v, subs, via.get(vid, ""), fetched_at) for vid, v in videos.items()], stopped


def naver_body(code: str, name: str, today) -> dict:
    start = today - timedelta(days=NAVER_DAYS)
    return {"startDate": start.isoformat(), "endDate": today.isoformat(), "timeUnit": "week",
            "category": [{"name": name, "param": [code]}]}


def collect_naver(client: httpx.Client, key_id: str, key: str, categories: dict[str, str],
                  clock: Clock = _now) -> list[dict]:
    """분야마다 따로 묻는다(비율은 한 응답 안 최댓값이 100이라, 분야마다 제 추세로 본다). 판매량이 아니라 관심 추세다."""
    headers = {"X-NCP-APIGW-API-KEY-ID": key_id, "X-NCP-APIGW-API-KEY": key, "Content-Type": "application/json"}
    now = clock()
    out = []
    for code, name in categories.items():
        body = naver_body(code, name, now.date())
        try:
            r = client.post(NAVER_URL, headers=headers, json=body)
        except httpx.HTTPError as e:
            raise TrendError(f"네이버 쇼핑인사이트 {code} 요청 실패: {type(e).__name__}") from None
        if r.status_code != 200:
            raise TrendError(scrub(f"네이버 쇼핑인사이트 {code} 응답 {r.status_code} {r.text[:200]}", [key_id, key]))
        res = r.json()["results"][0]
        out.append({"source": "naver", "id": f"naver:{code}", "category_code": code, "name": name,
                    "time_unit": "week", "start_date": body["startDate"], "end_date": body["endDate"],
                    "fetched_at": now.isoformat(timespec="seconds"), "data": res.get("data", [])})
    return out


def fresh(clock: Clock = _now) -> Callable[[dict], bool]:
    limit = clock() - timedelta(days=RETENTION_DAYS)
    return lambda r: datetime.fromisoformat(r["fetched_at"]) >= limit


def _category(text: str) -> tuple[str, str]:
    code, sep, name = text.partition("=")
    if not sep or not code.strip().isdigit() or not name.strip():
        raise argparse.ArgumentTypeError("코드=이름 꼴로 준다(예: 50000000=패션의류)")
    return code.strip(), name.strip()


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None,
         clock: Clock = _now, env_file: Path = ENV_FILE, data: Path = DATA) -> int:
    parser = argparse.ArgumentParser(description="YouTube·네이버 쇼핑인사이트 트렌드를 공식 API로 모은다")
    parser.add_argument("--youtube", action="store_true")
    parser.add_argument("--naver", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="부르지 않고 할 일과 예상 할당만 보인다")
    parser.add_argument("--category", type=_category, action="append", default=[], metavar="코드=이름",
                        help="네이버 분야 더하기(문서·cat_id로 확인한 코드만)")
    args = parser.parse_args(argv)
    youtube, naver = (args.youtube or not args.naver), (args.naver or not args.youtube)
    categories = NAVER_CATEGORIES | dict(args.category)

    from runner.config import load_env_file  # worker의 KEY=VALUE 읽기(이미 있는 환경 변수가 이긴다)

    load_env_file(env_file)
    need = (["YOUTUBE_API_KEY"] if youtube else []) + (["NAVER_API_HUB_KEY_ID", "NAVER_API_HUB_KEY"] if naver else [])
    missing = [k for k in need if not os.environ.get(k)]
    quota = Quota(data / QUOTA_FILE, clock=clock)

    if args.dry_run:
        if missing:
            print(f"키 없음: {', '.join(missing)}(studio/.env에 채운다)")
        if youtube:
            search = len(SEARCH_QUERIES) * SEARCH_PAGES
            # 50개씩 묻으므로 상세·채널 호출은 각각 검색·차트 호출 수를 넘지 않는다
            print(f"YouTube: 차트 videos.list ≤ {CHART_PAGES}회, search.list ≤ {search}회"
                  f"(검색어 {len(SEARCH_QUERIES)}개 × {SEARCH_PAGES}쪽), 상세 videos.list ≤ {search}회,"
                  f" channels.list ≤ {CHART_PAGES + search}회")
            plan = (CHART_PAGES * QUOTA_COST["videos.list"] + search * QUOTA_COST["search.list"]
                    + search * QUOTA_COST["videos.list"] + (CHART_PAGES + search) * QUOTA_COST["channels.list"])
            print(f"예상 최대 {plan}단위, 오늘(태평양 시각) 이미 {quota.used()}단위, 상한 {quota.cap}단위")
        if naver:
            for code, name in categories.items():
                print(f"네이버 {code} {name}: {json.dumps(naver_body(code, name, clock().date()), ensure_ascii=False)}")
            print(f"분야 {len(categories)}개(shopping_series 기준 10개)")
        return 0

    if missing:
        print(f"studio/.env에 {', '.join(missing)}를 채운다")
        return 2
    secrets = [os.environ.get(k, "") for k in need]
    try:
        with httpx.Client(transport=transport, timeout=30) as client:
            if youtube:
                rows, stopped = collect_youtube(client, os.environ["YOUTUBE_API_KEY"], quota, clock)
                total = merge_jsonl(data / YOUTUBE_FILE, rows, fresh(clock))
                print(f"YouTube: 이번 {len(rows)}편, 파일 {total}편(중복 없음), 오늘 할당 {quota.used()}/{quota.cap}단위"
                      + (" · 상한으로 멈춤" if stopped else ""))
            if naver:
                rows = collect_naver(client, os.environ["NAVER_API_HUB_KEY_ID"], os.environ["NAVER_API_HUB_KEY"],
                                     categories, clock)
                total = merge_jsonl(data / NAVER_FILE, rows)
                print(f"네이버 쇼핑인사이트: 이번 {len(rows)}개 분야, 파일 {total}개 분야")
    except TrendError as e:
        print(scrub(str(e), secrets))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
