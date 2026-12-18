"""오프라인 역지오코딩: 좌표를 가장 가까운 도시 이름(한국어가 있으면 한국어)으로 바꾼다.

데이터는 GeoNames(CC BY 4.0) cities15000과 alternateNamesV2의 ko 이름으로 만든 표(assets/geo/cities.tsv, git 무시)다.
받기·만들기는 scripts/fetch_geonames.sh, 출처·라이선스는 assets/geo/LICENSES.txt. 표가 없으면 load_places()는 None이고
여행일지는 장소 없이(메모로만) 쓴다. 도시 수준 이름만 돌려주고, 좌표는 로그에 남기지 않는다.

표 형식(탭 구분, 머리줄 없음): 위도, 경도, 이름, 시간대(IANA 이름, 예 Asia/Seoul). 시간대 열이 없는 예전 3열 표도 읽는다
(그때 시간대는 모른다). 시간대는 영상 클립의 UTC 촬영 시각을 그 도시 현지 시각으로 바꾸는 데만 쓴다(media/video_meta.py).
"""

import io
import logging
import math
import os
import sys
from collections.abc import Iterable
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

GEO_DIR = Path(os.environ.get("CUTPICK_GEO_DIR") or Path(__file__).resolve().parent.parent / "assets" / "geo")
TABLE = "cities.tsv"
MAX_KM = 50  # 가장 가까운 도시가 이보다 멀면(바다, 외딴 곳) 이름을 붙이지 않는다
TZ_MAX_KM = 500  # 시간대는 도시 이름보다 넓게 본다(바다 위 배에서 찍은 영상도 가까운 해안 도시 시간대). 더 멀면 모른다
EARTH_KM = 6371.0


class Places:
    def __init__(self, rows: list[tuple]):
        """rows: (위도, 경도, 이름) 또는 (위도, 경도, 이름, 시간대 | None)."""
        if not rows:
            raise ValueError("도시 표가 비었다")
        self.lat = np.radians([r[0] for r in rows])
        self.lon = np.radians([r[1] for r in rows])
        self.names = [r[2] for r in rows]
        self.zones = [(r[3] or None) if len(r) > 3 else None for r in rows]

    def _nearest(self, lat: float, lon: float) -> tuple[int, float]:
        la, lo = math.radians(lat), math.radians(lon)
        h = (np.sin((self.lat - la) / 2) ** 2
             + math.cos(la) * np.cos(self.lat) * np.sin((self.lon - lo) / 2) ** 2)
        k = int(np.argmin(h))
        return k, 2 * EARTH_KM * math.asin(min(1.0, math.sqrt(h[k])))

    def nearest(self, lat: float, lon: float, max_km: float = MAX_KM) -> str | None:
        """가장 가까운 도시 이름. max_km보다 멀면 None."""
        k, km = self._nearest(lat, lon)
        return self.names[k] if km <= max_km else None

    def timezone(self, lat: float, lon: float, max_km: float = TZ_MAX_KM) -> str | None:
        """가장 가까운 도시의 시간대 이름. 표에 시간대 열이 없거나 max_km보다 멀면 None."""
        k, km = self._nearest(lat, lon)
        return self.zones[k] if km <= max_km else None


def load_places(path: Path | None = None) -> Places | None:
    path = path or GEO_DIR / TABLE
    if not path.is_file():
        log.warning("도시 표가 없어 사진 위치를 쓰지 않는다(worker/scripts/fetch_geonames.sh)")
        return None
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        lat, lon, name, *zone = line.split("\t")
        rows.append((float(lat), float(lon), name, zone[0] if zone else None))
    return Places(rows)


def _ko_name(names: list[tuple[str, bool, bool]], fallback: str) -> str:
    """ko 이름 (이름, 공식, 짧은 이름) 중 가장 짧은 것(서울특별시보다 서울). 같은 길이면 공식·짧은 이름을 먼저."""
    usable = [n for n in names if len(n[0]) >= 2]
    if not usable:
        return fallback
    return min(usable, key=lambda n: (len(n[0]), not n[1], not n[2]))[0]


def build_table(cities: Iterable[str], alternate_names: Iterable[str]) -> list[str]:
    """cities15000.txt 줄과 alternateNamesV2.txt 줄로 표 줄(위도, 경도, 이름, 시간대)을 만든다. 역사·구어 이름은 뺀다.
    시간대는 cities15000의 18번째 열(timezone)이고 없으면 열을 붙이지 않는다."""
    base: dict[str, tuple[str, str, str, str]] = {}
    for line in cities:
        f = line.rstrip("\n").split("\t")
        if len(f) > 5:
            base[f[0]] = (f[4], f[5], f[1], f[17].strip() if len(f) > 17 else "")
    ko: dict[str, list[tuple[str, bool, bool]]] = {}
    for line in alternate_names:
        f = line.rstrip("\n").split("\t")
        if len(f) < 8 or f[2] != "ko" or f[1] not in base:
            continue
        if f[6] == "1" or f[7] == "1":  # isColloquial, isHistoric
            continue
        ko.setdefault(f[1], []).append((f[3].strip(), f[4] == "1", f[5] == "1"))
    out = []
    for gid, (lat, lon, name, zone) in base.items():
        label = _ko_name(ko.get(gid, []), name).replace("\t", " ")
        out.append(f"{float(lat):.4f}\t{float(lon):.4f}\t{label}" + (f"\t{zone}" if zone else ""))
    return out


def main(argv: list[str]) -> int:
    """python -m media.geo build CITIES_TXT ALTERNATE_NAMES_TXT(-는 표준 입력) OUT"""
    if len(argv) != 4 or argv[0] != "build":
        print(main.__doc__, file=sys.stderr)
        return 2
    _, cities, alt, out = argv
    with open(cities, encoding="utf-8") as c:
        if alt == "-":
            rows = build_table(c, io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"))
        else:
            with open(alt, encoding="utf-8") as a:
                rows = build_table(c, a)
    if not rows:
        print("도시가 0개다", file=sys.stderr)
        return 1
    Path(out).write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"도시 {len(rows)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
