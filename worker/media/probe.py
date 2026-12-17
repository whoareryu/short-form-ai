"""ffprobe·ffmpeg로 미디어 정보를 읽는다. 셸을 쓰지 않고 인자 목록으로만 부른다."""

import json
import re
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


HDR_TRANSFERS = {"arib-std-b67", "smpte2084"}
# 사용자 원본을 여는 ffmpeg·ffprobe 입력 옵션. 원본 -i 바로 앞에 둔다. 확장자 없는 원본이 DASH 목록(MPD) 같은
# 형식이면 작업자 PC의 다른 파일이나 http 주소를 열 수 있어, 영상 형식과 file 프로토콜만 허용한다
SOURCE_INPUT = ["-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts", "-protocol_whitelist", "file"]


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    width: int  # 회전을 적용한 화면 크기
    height: int
    rotation: int  # 도(°). 회전 메타데이터가 없으면 0
    has_audio: bool
    hdr: bool = False  # 전달 특성이 HLG(아이폰 HDR)나 PQ
    fps: float = 0.0  # 평균 프레임 수(초당). 모르면 0
    vfr: bool = False  # 프레임 시각 간격이 들쭉날쭉한 가변 프레임레이트(휴대폰 어두운 곳 등)


def probe(path: Path) -> MediaInfo:
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                          *SOURCE_INPUT, str(path)], check=True, capture_output=True, text=True).stdout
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
                     hdr=video.get("color_transfer") in HDR_TRANSFERS, fps=_rate(video.get("avg_frame_rate")),
                     vfr=_variable(path, video.get("time_base") or "1/1000"))


ROUNDING = Fraction(1, 1000)  # 초. 컨테이너가 시각을 ms로 반올림해 생기는 간격 흔들림(유튜브 1/16000의 16칸도 1ms)


def _variable(path: Path, time_base: str) -> bool:
    """영상 패킷 시각 간격이 중앙값에서 반올림 흔들림(1ms와 시간 단위 한 칸 중 큰 값)보다 더 벗어난 곳이 있으면 가변
    프레임레이트. r_frame_rate와 avg_frame_rate 차이로는 판정하지 않는다(유튜브 1/16000 mp4는 일정한데도 둘이 다르다).
    판정용 ffprobe가 실패하면(출력 없음) 가변이 아니라고 보고 main과 같은 경로로 간다.
    디코딩하지 않아 10분 1080p가 0.1~0.2초다(docs/review-verification/worker-vfr.md)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts",
                          "-of", "csv=p=0", *SOURCE_INPUT, str(path)], check=False, capture_output=True, text=True).stdout
    pts = sorted(int(x) for x in out.split() if x.lstrip("-").isdigit())
    gaps = [b - a for a, b in zip(pts, pts[1:])]
    if len(gaps) < 2:
        return False
    mid = sorted(gaps)[len(gaps) // 2]
    slack = max(1, ROUNDING / Fraction(time_base))
    return any(abs(g - mid) > slack for g in gaps)


def _rate(text: str | None) -> float:
    """ffprobe의 "30000/1001" 꼴 프레임 수. 0/0이나 없으면 0."""
    num, _, den = (text or "0/0").partition("/")
    try:
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def silences(path: Path, *, noise_db: float = -35, min_s: float = 0.6) -> list[tuple[float, float]]:
    """무음 구간 (시작, 끝) 목록. 끝까지 이어진 무음은 끝을 영상 길이로 맞춘다."""
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *SOURCE_INPUT, "-i", str(path), "-vn", "-af",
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
