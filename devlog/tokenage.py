"""인스타(메타) 토큰 교체 알림: devlog/.env의 IG_TOKEN_ISSUED(YYYY-MM-DD)로 발급 뒤 날 수를 세어 80일부터 알린다.

매일 09:00 인사이트 보고(devlog.insights_report)가 부른다. 알림은 보고 슬랙 맨 앞 한 줄과 scripts/notify.sh로 간다.
- 80일 이상: "토큰 교체 필요"를 하루 한 번(같은 날 다시 돌려도 한 번)
- 설정이 없거나 형식이 틀리면: 그 사실을 한 번만(값을 넣거나 고치면 다시 센다)
보낸 기록은 <base>/token-age.json. 토큰 값은 읽지도 쓰지도 않는다.
"""

import json
import os
from collections.abc import Callable
from datetime import date
from pathlib import Path

KEY = "IG_TOKEN_ISSUED"
WARN_DAYS = 80
LIFE_DAYS = 90
STATE = "token-age.json"


def notice(issued: str | None, today: date) -> tuple[str, str] | None:
    """(종류, 글). 알릴 것이 없으면 None."""
    if not issued:
        return "unset", f"인스타 토큰 발급일 미설정: devlog/.env에 {KEY}=YYYY-MM-DD를 넣으면 {LIFE_DAYS}일 만료 전에 알린다"
    try:
        day = date.fromisoformat(issued)
    except ValueError:
        return "invalid", f"인스타 토큰 발급일 형식이 틀렸다: devlog/.env의 {KEY}는 YYYY-MM-DD로 쓴다"
    age = (today - day).days
    if age < WARN_DAYS:
        return None
    return "old", (f"인스타 토큰 교체 필요: 발급({day}) 뒤 {age}일, {LIFE_DAYS}일에 만료된다. "
                   f"새 토큰을 devlog/.env IG_ACCESS_TOKEN에 넣고 {KEY}를 새 발급일로 바꾼다")


def check(base: Path, today: date, notify: Callable[[str, str], None], dry_run: bool = False,
          issued: str | None = None) -> str | None:
    """보낼 글을 돌려주고(슬랙 보고에 붙인다) notify로도 알린다. 이미 알린 것이면 None. dry_run은 기록·알림 없이 글만."""
    issued = os.environ.get(KEY, "").strip() if issued is None else issued
    found = notice(issued, today)
    path = base / STATE
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if found is None:
        if state and not dry_run:
            path.unlink(missing_ok=True)
        return None
    kind, text = found
    once = kind != "old"
    if state.get("kind") == kind and (once or state.get("on") == today.isoformat()):
        return None
    if not dry_run:
        notify("CutPick 인스타 토큰", text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"kind": kind, "on": today.isoformat()}) + "\n", encoding="utf-8")
    return text
