"""EDL과 덧씌우기 PNG로 숏폼 한 편을 만드는 FFmpeg 명령을 만든다.

컷은 trim/atrim + concat으로 잇고 1080×1920 화면을 만든 뒤 PNG를 시간 구간마다 덧씌운다. 가로 원본(9:16보다 넓은
영상)은 자르지 않고 훅 띠와 자막 영역 사이(1080×820)에 들어가게 줄여 세로 가운데에 두고, 위아래는 같은 영상을 화면 가득 키워 흐리게 깐다
(docs/design/worker-mac-pipeline.md 5.1). 세로 원본은 가운데 9:16을 잘라 채운다.
FFmpeg는 회전 메타데이터를 보고 화면을 자동으로 세우므로 MediaInfo의 화면 크기(width·height)만 쓴다.
"""

import re
import subprocess
from functools import lru_cache
from pathlib import Path

from media.probe import MediaInfo
from render.overlays import HOOK_BAND, SUB_TOP

OUT_W, OUT_H = 1080, 1920
THREADS = "4"  # 맥북 부담 한도(설계 3장)
FG_TOP, FG_BOTTOM = HOOK_BAND[1], SUB_TOP  # 가로 원본은 훅 띠와 자막 영역 사이(y 460~1280)에만 놓는다


@lru_cache(maxsize=1)
def video_encoder() -> list[str]:
    """맥 하드웨어 인코더. 없으면(CI 리눅스) libx264."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], check=True, capture_output=True, text=True).stdout
    if "h264_videotoolbox" in out:
        return ["-c:v", "h264_videotoolbox"]
    return ["-c:v", "libx264", "-preset", "veryfast"]


@lru_cache(maxsize=1)
def hdr_to_sdr_supported() -> bool:
    """FFmpeg 8 이상의 scale은 HLG·PQ를 SDR(bt709)로 바꾼다. 옛 버전(CI 리눅스)은 옵션을 몰라 실패한다."""
    out = subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, text=True).stdout
    m = re.match(r"ffmpeg version n?(\d+)\.", out)
    return bool(m) and int(m.group(1)) >= 8


# 아이폰 HDR(HLG) 원본을 그대로 8비트로 내리면 색이 바래 회색빛이 된다. 먼저 SDR(bt709)로 바꾼다
_TO_SDR = "scale=out_transfer=bt709:out_primaries=bt709:out_color_matrix=bt709:out_range=tv,format=yuv420p"


def _crop(width: int, height: int) -> str:
    """가운데 9:16 크기(짝수). 이미 9:16이면 그대로다."""
    if width * 16 > height * 9:
        width = height * 9 // 16
    else:
        height = width * 16 // 9
    return f"crop={width - width % 2}:{height - height % 2}"


def _frame(width: int, height: int) -> str:
    """[vc]를 1080×1920 [o0]으로. 흐림은 1/4 크기에서 해 맥북 부담을 줄이고, 배경을 조금 어둡게 해 글자를 돋운다."""
    if width * 16 <= height * 9:
        return f"[vc]{_crop(width, height)},scale={OUT_W}:{OUT_H},setsar=1[o0]"
    small_w, small_h = OUT_W // 4, OUT_H // 4
    return (f"[vc]split=2[bg0][fg0];"
            f"[bg0]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,crop={small_w}:{small_h},"
            f"boxblur=10:2,eq=brightness=-0.1,scale={OUT_W}:{OUT_H},setsar=1[bg];"
            f"[fg0]scale={OUT_W}:{FG_BOTTOM - FG_TOP}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"setsar=1[fg];"
            # 화면 가운데에 두되(16:9는 y 656~1264 그대로) 넘치면 빈 영역 안으로 민다
            f"[bg][fg]overlay=(W-w)/2:min(max((H-h)/2\\,{FG_TOP})\\,{FG_BOTTOM}-h)[o0]")


def _num(x: float) -> str:
    return f"{x:.3f}"  # 밀리초까지. 유효 숫자로 자르면(:g) 긴 영상에서 시각이 뭉개진다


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
    to_sdr = info.hdr and hdr_to_sdr_supported()
    graph.append(f"{pads}concat=n={len(cuts)}:v=1:a={int(audio)}" + ("[vhdr]" if to_sdr else "[vc]")
                 + ("[ac]" if audio else ""))
    if to_sdr:
        graph.append(f"[vhdr]{_TO_SDR}[vc]")
    graph.append(_frame(info.width, info.height))
    for k, (_, start, end) in enumerate(overlays):
        graph.append(f"[o{k}][{k + 1}:v]overlay=0:0:enable='between(t,{_num(start)},{_num(end)})'[o{k + 1}]")
    graph.append(f"[o{len(overlays)}]format=yuv420p[vout]")

    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS, "-i", str(src)]
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    cmd += ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS, "-map", "[vout]"]
    cmd += ["-map", "[ac]", "-c:a", "aac"] if audio else ["-an"]
    return cmd + [*video_encoder(), "-b:v", "8M", "-threads", THREADS, str(out)]
