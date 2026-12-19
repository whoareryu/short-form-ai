"""서비스 영상 배경음악 목록(CC0·CC BY). 곡 출처는 assets/music/LICENSES.txt, 받기는 scripts/fetch_music.sh.

분위기마다 곡이 여럿이다. track_for에 key(프로젝트 id)를 주면 돌려 쓴다: 같은 key는 전에 받은 곡을 다시 받고(훅 제목을
고쳐 다시 렌더해도 곡이 같다), 새 key는 그 분위기에서 가장 오래 안 쓴 곡(안 쓴 곡은 목록 순)을 받는다. 그래서 곡이 둘
이상이면 같은 곡이 연달아 나오지 않는다. 기록은 작업자 PC 파일 하나(RECENT_FILE)다. key가 없으면 늘 목록 첫 곡이다.
CC BY 곡은 credit_for의 문구를 영상 끝 카드에 적는다(CC0는 빈 문자열).
"""

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

MUSIC_DIR = Path(os.environ.get("CUTPICK_MUSIC_DIR") or Path(__file__).resolve().parent.parent / "assets" / "music")
RECENT_FILE = Path(os.environ.get("CUTPICK_MUSIC_RECENT") or Path.home() / ".cache" / "cutpick" / "music-recent.json")
RECENT_MAX = 200  # 기록에 남기는 (key, 곡) 수

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Track:
    name: str  # 파일 이름
    start: float  # 시작 초(60초 영상이 끝나기 전에 곡이 끝나지 않게 고름)
    credit: str = ""  # CC BY 출처 표기(영상 끝 카드). CC0는 빈 문자열


def _by(title: str, artist: str, license_: str) -> str:
    return f'음악 "{title}" by {artist} ({license_}, 편집됨) · freemusicarchive.org'


# 분위기 -> 곡 목록. 첫 곡은 key 없이 부를 때 쓰는 곡이라 예전 곡을 앞에 둔다
_TRACKS = {
    "calm": [
        Track("projector-screen.mp3", 6.0),
        Track("day-bird.mp3", 148.0, _by("Day Bird", "Broke For Free", "CC BY 3.0")),
        Track("acoustic-meditation.mp3", 124.0, _by("ACOUSTIC MEDITATION", "Jason Shaw", "CC BY 3.0 US")),
        Track("someone-elses-memories.mp3", 149.0, _by("Someone Else's Memories", "Revolution Void", "CC BY 3.0")),
        Track("sluice.mp3", 62.0, _by("Sluice", "Sawako", "CC BY 3.0 US")),
    ],
    "bright": [
        Track("doodles.mp3", 0.0),
        Track("go-to-the-picnic.mp3", 76.0),
        Track("something-elated.mp3", 65.0, _by("Something Elated", "Broke For Free", "CC BY 3.0 US")),
    ],
    "upbeat": [
        Track("pop-city.mp3", 0.0),
        Track("enthusiast.mp3", 41.0, _by("Enthusiast", "Tours", "CC BY 3.0")),
        Track("disco-high.mp3", 45.5, _by("Disco High", "UltraCat", "CC BY 3.0")),
    ],
}


def _read_recent(path: Path) -> list[list[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [[str(k), str(n)] for k, n in data]
    except (OSError, ValueError, TypeError):
        return []


def _pick(names: list[str], key: str, recent_file: Path) -> str:
    recent = _read_recent(recent_file)
    for k, n in reversed(recent):
        if k == key and n in names:
            return n
    last_use = {n: i for i, (_, n) in enumerate(recent)}
    name = min(names, key=lambda n: last_use.get(n, -1))  # 같으면 목록 앞 곡
    recent = (recent + [[key, name]])[-RECENT_MAX:]
    try:
        recent_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = recent_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(recent, ensure_ascii=False), encoding="utf-8")
        tmp.replace(recent_file)
    except OSError as e:  # 기록을 못 남겨도 영상은 만든다
        log.warning("배경음악 기록을 남기지 못했다(%s): %s", recent_file, e)
    return name


def track_for(mood: str, music_dir: Path = MUSIC_DIR, key: str | None = None,
              recent_file: Path | None = None) -> tuple[Path, float] | None:
    """분위기에 맞는 (곡 경로, 시작 초). 파일이 있는 곡만 고르고, 하나도 없으면 None. 모르는 분위기는 ValueError."""
    if mood not in _TRACKS:
        raise ValueError(f"알 수 없는 분위기: {mood}")
    found = [t for t in _TRACKS[mood] if (music_dir / t.name).is_file()]
    if not found:
        return None
    track = found[0]
    if key is not None:
        name = _pick([t.name for t in found], key, recent_file or RECENT_FILE)
        track = next(t for t in found if t.name == name)
    return music_dir / track.name, track.start


def credit_for(path: Path) -> str:
    """곡 파일의 출처 표기 문구. CC0 곡이나 목록에 없는 파일은 빈 문자열."""
    for tracks in _TRACKS.values():
        for t in tracks:
            if t.name == path.name:
                return t.credit
    return ""
