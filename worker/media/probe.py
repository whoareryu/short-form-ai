"""ffprobe·ffmpeg로 미디어 정보를 읽는다. 셸을 쓰지 않고 인자 목록으로만 부른다."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


HDR_TRANSFERS = {"arib-std-b67", "smpte2084"}


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    width: int  # 회전을 적용한 화면 크기
    height: int
    rotation: int  # 도(°). 회전 메타데이터가 없으면 0
    has_audio: bool
    hdr: bool = False  # 전달 특성이 HLG(아이폰 HDR)나 PQ
    fps: float = 0.0  # 평균 프레임 수(초당). 모르면 0


def probe(path: Path) -> MediaInfo:
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                          str(path)], check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError("영상 스트림이 없다")
    rotation = 0
    for side in video.get("side_data_list", []):
        if "rotation" in side:
            rotation = int(round(float(side["rotation"])))
    if not rotation and "rotate" in video.get("tags", {}):
        rotation = int(video["tags"]["rotate"])
    width, height = int(video["width"]), int(video["height"])
    if abs(rotation) % 180 == 90:
        width, height = height, width
    duration = float(data["format"].get("duration") or video.get("duration") or 0)
    return MediaInfo(duration=duration, width=width, height=height, rotation=rotation,
                     has_audio=any(s.get("codec_type") == "audio" for s in streams),
                     hdr=video.get("color_transfer") in HDR_TRANSFERS, fps=_rate(video.get("avg_frame_rate")))


def _rate(text: str | None) -> float:
    """ffprobe의 "30000/1001" 꼴 프레임 수. 0/0이나 없으면 0."""
    num, _, den = (text or "0/0").partition("/")
    try:
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def silences(path: Path, *, noise_db: float = -35, min_s: float = 0.6) -> list[tuple[float, float]]:
    """무음 구간 (시작, 끝) 목록. 끝까지 이어진 무음은 끝을 영상 길이로 맞춘다."""
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                           f"silencedetect=noise={noise_db}dB:d={min_s}", "-f", "null", "-"],
                          check=True, capture_output=True, text=True)
    spans: list[tuple[float, float]] = []
    start: float | None = None
    for line in proc.stderr.splitlines():
        if m := re.search(r"silence_start: (-?[\d.]+)", line):
            start = max(0.0, float(m.group(1)))
        elif (m := re.search(r"silence_end: ([\d.]+)", line)) and start is not None:
            spans.append((start, float(m.group(1))))
            start = None
    if start is not None:
        spans.append((start, probe(path).duration))
    return spans
