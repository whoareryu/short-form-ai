"""가장 최근에 올린 날의 인사이트를 한 번 불러 상태 코드와 지표만 보여 준다(사람이 터미널에서 돌리는 확인용).

worker/.venv/bin/python devlog/scripts/check_insights.py   # 저장소 루트에서. 토큰은 출력하지 않는다.
"""

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from devlog import ROOT  # noqa: E402
from devlog.publish import BASIC_METRICS, GRAPH, METRICS, VERSION, load_config  # noqa: E402


def latest_media_id(base: Path) -> tuple[str, str] | None:
    for day in sorted((d for d in base.iterdir() if d.is_dir()), reverse=True):
        marker = day / "published.json"
        if marker.exists():
            media_id = json.loads(marker.read_text(encoding="utf-8")).get("media_id")
            if media_id:
                return day.name, media_id
    return None


def main() -> int:
    found = latest_media_id(ROOT / "devlog" / "out")
    if not found:
        print("media_id가 있는 게시 기록이 없다")
        return 1
    day, media_id = found
    cfg = load_config()
    headers = {"Authorization": f"Bearer {cfg.token}"}
    url = f"{GRAPH}/{VERSION}/{media_id}/insights"
    res = httpx.get(url, headers=headers, params={"metric": METRICS}, timeout=60)
    print(f"{day} 넓은 지표 상태 코드 {res.status_code}")
    if res.status_code != 200:
        print(res.text[:300])
        res = httpx.get(url, headers=headers, params={"metric": BASIC_METRICS}, timeout=60)
        print(f"{day} 기본 지표 상태 코드 {res.status_code}")
        if res.status_code != 200:
            print(res.text[:300])
            return 1
    for item in res.json().get("data", []):
        print(item.get("name"), [v.get("value") for v in item.get("values", [])])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
