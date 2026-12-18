"""영상 클립의 촬영 시각과 위치를 컨테이너 태그에서 읽는다(영상 여행일지·브이로그, 계약 docs/spec/editing-worker-contract.md 3장).

ffprobe가 보여 주는 형식(format) 태그만 본다. 휴대폰이 따로 넣는 위치 데이터 스트림(timed metadata)은 읽지 않는다
(메타를 지운 사본에는 영상·소리 스트림 하나씩만 남기므로 그 스트림도 사라진다).
- 시각: `com.apple.quicktime.creationdate`(현지 시각과 오프셋, 예 2026-12-03T14:05:00+0900)를 먼저 쓰고 현지 시각 그대로
  둔다. 없으면 `creation_time`(UTC)을 그 위치 도시의 시간대(GeoNames 표 4번째 열)로, 시간대를 모르면
  `CUTPICK_DEFAULT_TZ`(기본 Asia/Seoul)로 바꾼다.
- 위치: `com.apple.quicktime.location.ISO6709`, `location`, `location-eng`의 ISO 6709 문자열(+35.1587+129.1604/)을 읽는다.

좌표는 작업자 안에서만 쓴다. 이 모듈은 좌표를 로그에 남기지 않는다(ffprobe 출력도 남기지 않는다).
"""

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from media.geo import Places
from media.probe import SOURCE_INPUT

DEFAULT_TZ = "Asia/Seoul"
APPLE_DATE = "com.apple.quicktime.creationdate"
LOCATION_KEYS = ("com.apple.quicktime.location.ISO6709", "location", "location-eng")
_ISO6709 = re.compile(r"^\s*([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)")


def format_tags(path: Path) -> dict[str, str]:
    """ffprobe 형식 태그(키는 소문자). 읽지 못하면 빈 dict."""
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", *SOURCE_INPUT, str(path)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        return {}
    try:
        tags = json.loads(proc.stdout).get("format", {}).get("tags") or {}
    except ValueError:
        return {}
    return {str(k).lower(): str(v) for k, v in tags.items()}


def parse_iso6709(text: str) -> tuple[float, float] | None:
    """"+35.1587+129.1604+012.000/" 꼴의 십진 도(°) 좌표. 범위 밖이거나 (0, 0)이면 None."""
    m = _ISO6709.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def _apple_local(text: str) -> str | None:
    """Apple creationdate의 현지 시각 부분 "YYYY-MM-DDTHH:MM:SS"."""
    try:
        return datetime.fromisoformat(text.strip()[:19]).isoformat()
    except ValueError:
        return None


def _zone(name: str | None) -> ZoneInfo | None:
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _utc_to_local(text: str, zone: ZoneInfo) -> str | None:
    try:
        moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if moment.year < 1971:  # 0 값으로 채운 카메라(1904·1970년)는 시각을 모르는 것이다
        return None
    return moment.astimezone(zone).replace(tzinfo=None, microsecond=0).isoformat()


def read_clip_meta(path: Path, places: Places | None = None) -> tuple[str | None, tuple[float, float] | None]:
    """(촬영 현지 시각 "YYYY-MM-DDTHH:MM:SS" 또는 None, (위도, 경도) 또는 None). places는 UTC 시각의 시간대를 고를 도시 표."""
    tags = format_tags(path)
    coords = next((c for k in LOCATION_KEYS if (c := parse_iso6709(tags.get(k.lower(), ""))) is not None), None)
    taken = _apple_local(tags[APPLE_DATE]) if tags.get(APPLE_DATE) else None
    if taken is None and tags.get("creation_time"):
        zone = _zone(places.timezone(*coords)) if places is not None and coords is not None else None
        zone = zone or _zone(os.environ.get("CUTPICK_DEFAULT_TZ")) or ZoneInfo(DEFAULT_TZ)
        taken = _utc_to_local(tags["creation_time"], zone)
    return taken, coords
