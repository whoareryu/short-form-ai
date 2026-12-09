"""배경음악 고르기. 곡 목록·출처·라이선스는 music/LICENSES.txt와 같다. 곡 파일은 scripts/fetch_music.sh로 받는다."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

MUSIC_DIR = Path(__file__).resolve().parent / "music"


@dataclass(frozen=True)
class Track:
    file: str
    title: str
    artist: str
    page: str
    license: str  # "CC0" 또는 "CC BY 4.0" 같은 이름
    start: float  # 곡 앞 조용한 도입을 건너뛰는 시작 시각(초)

    @property
    def needs_credit(self) -> bool:
        return self.license != "CC0"

    def credit(self) -> str:
        return f"음악: {self.title} - {self.artist} ({self.license}, Free Music Archive)"


TRACKS = [
    Track("doodles.mp3", "Doodles", "HoliznaCC0", "https://freemusicarchive.org/music/holiznacc0/public-domain-lofi/"
          "doodles-lofi-happy-mp3/", "CC0", 0.0),
    Track("projector-screen.mp3", "Projector Screen", "HoliznaCC0", "https://freemusicarchive.org/music/holiznacc0/"
          "public-domain-lofi/projector-screen-lofi-happy-mp3/", "CC0", 6.0),
    Track("bubbles.mp3", "Bubbles", "HoliznaCC0", "https://freemusicarchive.org/music/holiznacc0/public-domain-lofi/"
          "bubbles-lofi-bright-relaxed/", "CC0", 14.0),
    Track("pop-city.mp3", "Pop City", "Komiku", "https://freemusicarchive.org/music/Komiku/"
          "Helice_Awesome_Dance_Adventure_/pop-city/", "CC0", 0.0),
]


def pick(day: date, tracks: list[Track] = TRACKS) -> Track:
    """날짜로 곡을 돌려 가며 고른다(같은 날은 늘 같은 곡)."""
    return tracks[day.toordinal() % len(tracks)]


def path(track: Track, folder: Path = MUSIC_DIR) -> Path:
    p = folder / track.file
    if not p.is_file():
        raise FileNotFoundError(f"{p}가 없다. devlog/scripts/fetch_music.sh로 곡을 받는다")
    return p
