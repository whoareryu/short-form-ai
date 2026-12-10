"""사진 홍보 영상 배경음악 목록(CC0). 곡 출처는 assets/music/LICENSES.txt, 받기는 scripts/fetch_music.sh."""

import os
from pathlib import Path

MUSIC_DIR = Path(os.environ.get("CUTPICK_MUSIC_DIR") or Path(__file__).resolve().parent.parent / "assets" / "music")

# 분위기 -> (파일 이름, 시작 초)
_TRACKS = {
    "calm": ("projector-screen.mp3", 6.0),
    "bright": ("doodles.mp3", 0.0),
    "upbeat": ("pop-city.mp3", 0.0),
}


def track_for(mood: str, music_dir: Path = MUSIC_DIR) -> tuple[Path, float] | None:
    """분위기에 맞는 (곡 경로, 시작 초). 곡 파일이 없으면 None, 모르는 분위기는 ValueError."""
    if mood not in _TRACKS:
        raise ValueError(f"알 수 없는 분위기: {mood}")
    name, start = _TRACKS[mood]
    path = music_dir / name
    return (path, start) if path.is_file() else None
