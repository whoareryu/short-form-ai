"""EDL과 덧씌우기 PNG로 숏폼 한 편을 만드는 FFmpeg 명령을 만든다.

컷은 trim/atrim + concat으로 잇고, 9:16 가운데를 잘라 1080×1920으로 맞춘 뒤 PNG를 시간 구간마다 덧씌운다.
FFmpeg는 회전 메타데이터를 보고 화면을 자동으로 세우므로 MediaInfo의 화면 크기(width·height)만 쓴다.
"""

import subprocess
from functools import lru_cache
from pathlib import Path

from media.probe import MediaInfo

OUT_W, OUT_H = 1080, 1920
THREADS = "4"  # 맥북 부담 한도(설계 3장)


@lru_cache(maxsize=1)
def video_encoder() -> list[str]:
    """맥 하드웨어 인코더. 없으면(CI 리눅스) libx264."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], check=True, capture_output=True, text=True).stdout
    if "h264_videotoolbox" in out:
        return ["-c:v", "h264_videotoolbox"]
    return ["-c:v", "libx264", "-preset", "veryfast"]


def _crop(width: int, height: int) -> str:
    """가운데 9:16 크기(짝수). 이미 9:16이면 그대로다."""
    if width * 16 > height * 9:
        width = height * 9 // 16
    else:
        height = width * 16 // 9
    return f"crop={width - width % 2}:{height - height % 2}"


def _num(x: float) -> str:
    return f"{x:g}"


def build_command(src: Path, info: MediaInfo, edl: dict, overlays: list[tuple[Path, float, float]],
                  out: Path) -> list[str]:
    cuts = edl["cuts"]
    audio = info.has_audio
    graph = []
    for i, cut in enumerate(cuts):
        a, b = _num(cut["start"]), _num(cut["end"])
        graph.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]")
        if audio:
            graph.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
    pads = "".join(f"[v{i}]" + (f"[a{i}]" if audio else "") for i in range(len(cuts)))
    graph.append(f"{pads}concat=n={len(cuts)}:v=1:a={int(audio)}[vc]" + ("[ac]" if audio else ""))
    graph.append(f"[vc]{_crop(info.width, info.height)},scale={OUT_W}:{OUT_H},setsar=1[o0]")
    for k, (_, start, end) in enumerate(overlays):
        graph.append(f"[o{k}][{k + 1}:v]overlay=0:0:enable='between(t,{_num(start)},{_num(end)})'[o{k + 1}]")
    graph.append(f"[o{len(overlays)}]format=yuv420p[vout]")

    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS, "-i", str(src)]
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    cmd += ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS, "-map", "[vout]"]
    cmd += ["-map", "[ac]", "-c:a", "aac"] if audio else ["-an"]
    return cmd + [*video_encoder(), "-b:v", "8M", "-threads", THREADS, str(out)]
