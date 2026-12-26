"""EDL과 덧씌우기 PNG로 숏폼 한 편을 만드는 FFmpeg 명령을 만든다.

컷은 trim/atrim + concat으로 잇고(원본은 컷마다 시작 1초 앞에서 열어 그 앞을 디코딩하지 않는다) 1080×1920 화면을 만든 뒤 PNG를 시간 구간마다 덧씌운다. 가로 원본(9:16보다 넓은
영상)은 자르지 않고 훅 띠와 자막 영역 사이(1080×820)에 들어가게 줄여 세로 가운데에 두고, 위아래는 같은 영상을 화면 가득 키워 흐리게 깐다
(docs/design/worker-mac-pipeline.md 5.1). 세로 원본은 가운데 9:16을 잘라 채운다.
EDL reframe가 있으면 흐린 배경 없이 원본 높이 전체의 9:16 크롭을 주인공 얼굴을 따라 옮겨 화면을 채운다. 크롭 x는 sendcmd가
출력 프레임마다 넣는다(docs/design/worker-reframe.md 4.2).
FFmpeg는 회전 메타데이터를 보고 화면을 자동으로 세우므로 MediaInfo의 화면 크기(width·height)만 쓴다.
"""

import re
import subprocess
from fractions import Fraction
from functools import lru_cache
from math import ceil
from pathlib import Path

from faces.reframe import cx_at
from media.probe import SOURCE_INPUT, MediaInfo
from render.overlays import HOOK_BAND, HOOK_BOTTOM, SUB_TOP

OUT_W, OUT_H = 1080, 1920
THREADS = "4"  # 맥북 부담 한도(설계 3장)
# 컷마다 원본을 시작보다 이만큼 앞에서 연다. 그 앞은 디코딩하지 않는다(원본 뒤쪽 컷도 빠르다, 2026-12-14 측정)
SEEK_MARGIN = 1.0
# 원본(폰 영상)의 위치 좌표·촬영 시각·챕터를 결과 파일에 옮기지 않는다. FFmpeg는 기본으로 첫 입력의 전역 메타데이터를 옮긴다
NO_METADATA = ["-map_metadata", "-1", "-map_chapters", "-1"]
FG_TOP, FG_BOTTOM = HOOK_BAND[1], SUB_TOP  # 홍보 사진(promo)·개발 일지 무대(devlog)의 위아래 끝(y 460~1280)
# 숏폼 가로 원본은 숏폼 훅 띠(210~510, 2026-12-27 릴스 자막 배치 가이드) 아래부터 놓는다(y 510~1280, 1080×770 칸).
# 16:9는 높이 608이라 자리 그대로(656~1264), 4:3·1:1처럼 더 높은 원본만 조금 작아져 훅 띠에 가리지 않는다
SHORT_FG_TOP = HOOK_BOTTOM


@lru_cache(maxsize=1)
def video_encoder() -> list[str]:
    """맥 하드웨어 인코더, 다음은 NVIDIA NVENC(시험 인코딩이 될 때만), 둘 다 아니면 libx264.

    Ubuntu apt의 ffmpeg는 GPU가 없어도 목록에 h264_nvenc를 넣으므로 목록만 믿지 않는다
    (docs/design/worker-linux-gpu.md 3.1). 프로세스에서 한 번만 잰다.
    """
    out = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], check=True, capture_output=True, text=True).stdout
    if "h264_videotoolbox" in out:
        return ["-c:v", "h264_videotoolbox"]
    if "h264_nvenc" in out and _nvenc_works():
        return ["-c:v", "h264_nvenc", "-preset", "p4"]
    return ["-c:v", "libx264", "-preset", "veryfast"]


def _nvenc_works() -> bool:
    test = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=256x256:d=0.1", "-c:v", "h264_nvenc",
            "-f", "null", "-"]
    return subprocess.run(test, capture_output=True).returncode == 0


@lru_cache(maxsize=1)
def hdr_to_sdr_supported() -> bool:
    """FFmpeg 8 이상의 scale은 HLG·PQ를 SDR(bt709)로 바꾼다. 옛 버전(CI 리눅스)은 옵션을 몰라 실패한다."""
    out = subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, text=True).stdout
    m = re.match(r"ffmpeg version n?(\d+)\.", out)
    return bool(m) and int(m.group(1)) >= 8


# 아이폰 HDR(HLG) 원본을 그대로 8비트로 내리면 색이 바래 회색빛이 된다. 먼저 SDR(bt709)로 바꾼다
# intent=perceptual: 톤 매핑을 켠다. 없으면 하이라이트가 하얗게 날아간다(실제 아이폰 HLG 영상을 유튜브 SDR과 비교해
# 평균 오차 36 → 7, 2026-12-11. tests/fixtures/iphone-hlg)
TO_SDR = ("scale=out_transfer=bt709:out_primaries=bt709:out_color_matrix=bt709:out_range=tv:intent=perceptual,"
          "format=yuv420p")


def _crop_size(width: int, height: int) -> tuple[int, int]:
    """가운데 9:16 크기(짝수). 이미 9:16이면 그대로다."""
    if width * 16 > height * 9:
        width = height * 9 // 16
    else:
        height = width * 16 // 9
    return width - width % 2, height - height % 2


def _crop(width: int, height: int) -> str:
    return "crop={}:{}".format(*_crop_size(width, height))


def _portrait(width: int, height: int) -> bool:
    return width * 16 <= height * 9


def _frame(width: int, height: int) -> str:
    """[vc]를 1080×1920 [o0]으로. 흐림은 1/4 크기에서 해 맥북 부담을 줄이고, 배경을 조금 어둡게 해 글자를 돋운다."""
    if _portrait(width, height):
        return f"[vc]{_crop(width, height)},scale={OUT_W}:{OUT_H},setsar=1[o0]"
    small_w, small_h = OUT_W // 4, OUT_H // 4
    return (f"[vc]split=2[bg0][fg0];"
            f"[bg0]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,crop={small_w}:{small_h},"
            f"boxblur=10:2,eq=brightness=-0.1,scale={OUT_W}:{OUT_H},setsar=1[bg];"
            f"[fg0]scale={OUT_W}:{FG_BOTTOM - SHORT_FG_TOP}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"setsar=1[fg];"
            # 화면 가운데에 두되(16:9는 y 656~1264 그대로) 넘치면 빈 영역 안으로 민다
            f"[bg][fg]overlay=(W-w)/2:min(max((H-h)/2\\,{SHORT_FG_TOP})\\,{FG_BOTTOM}-h)[o0]")


def crop_xs(edl: dict, info: MediaInfo) -> list[int]:
    """리프레이밍 크롭의 출력 프레임별 왼쪽 x(짝수 화소). 프레임 n은 출력 n/fps초다."""
    fps = float(Fraction(rate(info.fps)))
    length = sum(c["end"] - c["start"] for c in edl["cuts"])
    cw, _ = _crop_size(info.width, info.height)
    xs = []
    for n in range(ceil(length * fps) + 1):
        x = cx_at(edl["reframe"], n / fps) * info.width - cw / 2
        x = int(min(max(x, 0), info.width - cw))
        xs.append(x - x % 2)
    return xs


def write_reframe_cmds(edl: dict, info: MediaInfo, path: Path) -> Path:
    """sendcmd 명령 파일. 0초와 x가 바뀌는 프레임마다 반 프레임 앞 시각에 `crop x`를 보낸다(시각 반올림에 밀리지
    않게). 명령이 하나도 없으면 sendcmd가 실패하므로 0초 명령은 늘 둔다."""
    fps = float(Fraction(rate(info.fps)))
    xs = crop_xs(edl, info)
    lines = [f"{max(0.0, (n - 0.5) / fps):.6f} crop x {x};" for n, x in enumerate(xs) if n == 0 or x != xs[n - 1]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _moving_crop(info: MediaInfo, x0: int, cmds: Path) -> str:
    cw, ch = _crop_size(info.width, info.height)
    return f"sendcmd=f='{cmds}',crop={cw}:{ch}:{x0}:{(info.height - ch) // 2}"


def _num(x: float) -> str:
    return f"{x:.3f}"  # 밀리초까지. 유효 숫자로 자르면(:g) 긴 영상에서 시각이 뭉개진다


def _inputs(src: Path, cuts: list[dict]) -> list[str]:
    """컷마다 원본 입력 하나. 컷 시작 SEEK_MARGIN초 앞으로 건너뛰어 열고, 자르기는 _cuts의 trim이 원본 시각 그대로 한다
    (명령 앞의 -copyts -start_at_zero). 그래서 남는 프레임·소리 표본이 원본 전체를 열 때와 같다.
    1초 안에서 시작하는 컷은 건너뛰지 않는다: -ss 0은 원본 시작 시각이 0이 아닐 때 오디오 앞 여분을 다르게 자른다."""
    cmd = []
    for cut in cuts:
        seek = round(cut["start"], 3) - SEEK_MARGIN
        cmd += ["-threads", THREADS, *(["-ss", _num(seek)] if seek > 0 else []), *SOURCE_INPUT, "-i", str(src)]
    return cmd


def _cuts(cuts: list[dict], info: MediaInfo, video: int | None, audio: int | None) -> list[str]:
    """컷을 이어 [vc](HDR이면 SDR로 바꾼 뒤)와 [ac]를 만든다. video·audio는 첫 컷 입력 번호(컷 i는 그 번호+i, 없으면 None).

    가변 프레임레이트 원본(info.vfr)만 영상을 자르기 전에 원본 시각 k/fps 격자(평균 프레임 수)로 맞춘다. 프레임마다 가장 가까운
    격자 칸에 넣으므로(round=near) 출력 n번째 프레임이 faces.timeline.source_time에서 반 프레임 안의 원본 시각이 되고,
    반 프레임보다 작은 시각 흔들림(1ms 단위 반올림 포함)에는 프레임이 겹치거나 빠지지 않는다. fps 뒤 시간 단위는 1/fps라
    trim이 시작·끝을 프레임 단위로 반올림하므로 마이크로초(AVTB)로 되돌린다. 일정한 원본은 손대지 않는다: 명령이 고치기
    전과 같다(docs/review-verification/worker-vfr.md)."""
    to_grid = f"fps={rate(info.fps)}:round=near,settb=AVTB," if info.vfr else ""
    graph = []
    for i, cut in enumerate(cuts):
        a, b = _num(cut["start"]), _num(cut["end"])
        if video is not None:
            graph.append(f"[{video + i}:v]{to_grid}trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]")
        if audio is not None:
            graph.append(f"[{audio + i}:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
    pads = "".join((f"[v{i}]" if video is not None else "") + (f"[a{i}]" if audio is not None else "")
                   for i in range(len(cuts)))
    video, audio = video is not None, audio is not None
    to_sdr = video and info.hdr and hdr_to_sdr_supported()
    graph.append(f"{pads}concat=n={len(cuts)}:v={int(bool(video))}:a={int(bool(audio))}"
                 + (("[vhdr]" if to_sdr else "[vc]") if video else "") + ("[ac]" if audio else ""))
    if to_sdr:
        graph.append(f"[vhdr]{TO_SDR}[vc]")
    return graph


def _finish(graph: list[str], overlays: list[tuple[Path, float, float]], first_png: int,
            look: str | None = None) -> list[str]:
    """[o0]에 색감 필터(있으면, render.luts)를 먼저 입히고, 그 위에 PNG(입력 first_png번부터)를 시간 구간마다 덧씌워
    [vout]으로. 색감이 글자보다 먼저라 자막 색은 바뀌지 않는다."""
    base = "o0"
    if look:
        graph.append(f"[o0]{look}[look]")
        base = "look"
    for k, (_, start, end) in enumerate(overlays):
        src = base if k == 0 else f"o{k}"
        graph.append(f"[{src}][{k + first_png}:v]overlay=0:0:enable='between(t,{_num(start)},{_num(end)})'[o{k + 1}]")
    graph.append(f"[{f'o{len(overlays)}' if overlays else base}]format=yuv420p[vout]")
    return graph


def _encode(cmd: list[str], graph: list[str], audio: bool, out: Path) -> list[str]:
    cmd = cmd + ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS, "-map", "[vout]"]
    cmd += ["-map", "[ac]", "-c:a", "aac"] if audio else ["-an"]
    return cmd + [*NO_METADATA, *video_encoder(), "-b:v", "8M", "-threads", THREADS, str(out)]


def build_command(src: Path, info: MediaInfo, edl: dict, overlays: list[tuple[Path, float, float]],
                  out: Path, cmds: Path | None = None, look: str | None = None) -> list[str]:
    """한 단계: 원본에서 바로 숏폼을 만든다(흐릴 얼굴이 없을 때). cmds는 리프레이밍 sendcmd 파일(없으면 지금 배치),
    look은 EDL filter의 색감 필터(render.luts.color_filter)."""
    audio = info.has_audio
    graph = _cuts(edl["cuts"], info, 0, 0 if audio else None)
    if cmds:
        graph.append(f"[vc]{_moving_crop(info, crop_xs(edl, info)[0], cmds)},scale={OUT_W}:{OUT_H},setsar=1[o0]")
    else:
        graph.append(_frame(info.width, info.height))
    cmd = ["ffmpeg", "-v", "error", "-y", "-copyts", "-start_at_zero", *_inputs(src, edl["cuts"])]
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    return _encode(cmd, _finish(graph, overlays, len(edl["cuts"]), look), audio, out)


# --- 두 단계: 얼굴을 흐릴 때(docs/design/worker-face-blur.md 4장) ---

def base_size(width: int, height: int, reframe: bool = False) -> tuple[int, int]:
    """첫 단계가 내보내는 앞 화면 크기. 리프레이밍은 키우지 않은 크롭 크기(16:9 1080p는 606×1080),
    세로 원본은 9:16을 잘라 1080×1920, 가로 원본은 폭 1080(높이 짝수)."""
    if reframe:
        return _crop_size(width, height)
    if _portrait(width, height):
        return OUT_W, OUT_H
    return OUT_W, max(2, round(OUT_W * height / width / 2) * 2)


def to_base_pixels(box: tuple[float, float, float, float], width: int, height: int,
                   crop_x: int | None = None) -> tuple[int, int, int, int]:
    """원본 화면 비율 상자 (x, y, w, h)를 앞 화면 화소 (x0, y0, x1, y1)로. crop_x는 그 프레임의 리프레이밍 크롭 x."""
    x, y, w, h = box
    bw, bh = base_size(width, height)
    if crop_x is not None:  # 리프레이밍: 키우지 않은 크롭이라 옮기기만 한다
        _, ch = _crop_size(width, height)
        ox, oy, sx, sy = float(crop_x), float((height - ch) // 2), 1.0, 1.0
    elif _portrait(width, height):  # 가운데 9:16을 잘라 늘린다
        cw, ch = _crop_size(width, height)
        ox, oy, sx, sy = (width - cw) / 2, (height - ch) / 2, bw / cw, bh / ch
    else:
        ox, oy, sx, sy = 0.0, 0.0, bw / width, bh / height
    return (int((x * width - ox) * sx), int((y * height - oy) * sy),
            round(((x + w) * width - ox) * sx), round(((y + h) * height - oy) * sy))


def rate(fps: float) -> str:
    """-r 값. 모르면 30. 29.97 같은 값은 30000/1001로."""
    return str(Fraction(fps or 30).limit_denominator(1001))


def build_decode_command(src: Path, info: MediaInfo, edl: dict, cmds: Path | None = None) -> list[str]:
    """첫 단계: 컷 잇기(+HDR 변환) → 앞 화면 크기로(리프레이밍은 움직이는 크롭만) → 일정한 프레임 수의 raw RGB를 표준 출력으로."""
    w, h = base_size(info.width, info.height, bool(cmds))
    graph = _cuts(edl["cuts"], info, 0, None)
    if cmds:
        graph.append(f"[vc]{_moving_crop(info, crop_xs(edl, info)[0], cmds)},setsar=1[vb]")
    elif _portrait(info.width, info.height):
        graph.append(f"[vc]{_crop(info.width, info.height)},scale={w}:{h},setsar=1[vb]")
    else:
        graph.append(f"[vc]scale={w}:{h},setsar=1[vb]")
    return ["ffmpeg", "-v", "error", "-copyts", "-start_at_zero", *_inputs(src, edl["cuts"]),
            "-filter_complex", ";".join(graph),
            "-filter_complex_threads", THREADS, "-map", "[vb]", "-r", rate(info.fps), "-f", "rawvideo",
            "-pix_fmt", "rgb24", "-"]


def build_encode_command(src: Path, info: MediaInfo, edl: dict, overlays: list[tuple[Path, float, float]],
                         out: Path, reframe: bool = False, look: str | None = None) -> list[str]:
    """둘째 단계: 표준 입력의 흐린 raw RGB + 원본 오디오 컷 → 한 단계와 같은 화면 만들기·덧씌우기·인코딩.
    리프레이밍이면 흐린 배경 없이 크롭을 1080×1920으로 키우기만 한다."""
    w, h = base_size(info.width, info.height, reframe)
    audio = info.has_audio
    graph = ["[0:v]null[vc]"]
    if audio:
        graph += _cuts(edl["cuts"], info, None, 1)
    graph.append(f"[vc]scale={OUT_W}:{OUT_H},setsar=1[o0]" if reframe else _frame(w, h))
    cmd = ["ffmpeg", "-v", "error", "-y", "-copyts", "-start_at_zero", "-threads", THREADS, "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", rate(info.fps), "-i", "-"]
    if audio:  # 소리는 원본에서 컷마다(입력 1번부터)
        cmd += _inputs(src, edl["cuts"])
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    return _encode(cmd, _finish(graph, overlays, 1 + (len(edl["cuts"]) if audio else 0), look), audio, out)
