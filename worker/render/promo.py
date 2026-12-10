"""사진 홍보 영상: 장면 사진 1080×1920 만들기, 훅·문구·끝 카드 PNG, FFmpeg 명령(docs/design/promo-video.md 7장).

시간표는 훅 1.5초(첫 장면 사진 위에 훅 띠) → 장면들(각 seconds) → 끝 카드 2.5초(마지막 장면 사진 위). 그래서 첫 장면은
훅만큼, 마지막 장면은 끝 카드만큼 길게 보여 준다. 장면 사이는 0.3초 xfade로 겹치는데, 전체 길이가 줄지 않도록 앞 장면
입력을 0.3초 더 길게 넣는다. 움직임은 zoompan(30fps)이고, 2배로 키운 뒤 잘라 정수 좌표 떨림을 줄인다.
"""

from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

from llm.compose import END_CARD_SECONDS, HOOK_SECONDS
from render.compose import FG_BOTTOM, FG_TOP, THREADS, _finish, _num, video_encoder
from render.overlays import CAPTION_TOP_CENTER, SUB_CENTER, H, W, end_card_png, hook_title_png, subtitle_png

FPS = 30
FADE = 0.3  # 장면 사이 xfade
ZOOM = 0.12  # 확대 1.0 → 1.12
PAN = 0.08  # 이동 폭: 화면 폭의 8%
PORTRAIT_MAX = 3 / 4  # 가로/세로가 이 값 이하(휴대폰 세로 사진 3:4까지)면 가운데를 잘라 채운다
LOUDNESS = -16  # 배경음악만 있는 영상(LUFS, devlog/video.py와 같다)
MUSIC_FADE_IN, MUSIC_FADE_OUT = 0.5, 1.5
MOTIONS = ["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "static"]


def scene_frame(photo: Path, dest: Path) -> Path:
    """EXIF 회전을 반영해 1080×1920 PNG로. 세로에 가까우면 가운데를 잘라 채우고, 아니면 흐린 배경 위
    훅 띠와 자막 영역 사이(y 460~1280)에 통째로 둔다(devlog/frames.py place와 같은 방식). 투명한 곳은 흰색이다."""
    with Image.open(photo) as raw:
        img = ImageOps.exif_transpose(raw).convert("RGBA")
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    white.alpha_composite(img)
    img = white.convert("RGB")
    if img.width <= img.height * PORTRAIT_MAX:
        frame = ImageOps.fit(img, (W, H), Image.Resampling.LANCZOS)
    else:
        small = ImageOps.fit(img, (W // 4, H // 4), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(8))
        frame = small.resize((W, H), Image.Resampling.BILINEAR).point(lambda v: int(v * 0.6))
        fg = ImageOps.contain(img, (W, FG_BOTTOM - FG_TOP), Image.Resampling.LANCZOS)
        frame.paste(fg, ((W - fg.width) // 2, min(max((H - fg.height) // 2, FG_TOP), FG_BOTTOM - fg.height)))
    frame.save(dest)
    return dest


def _lengths(scenes: list[dict]) -> list[float]:
    """장면마다 화면에 보이는 길이. 첫 장면에 훅, 마지막 장면에 끝 카드 시간을 더한다."""
    lengths = [float(s["seconds"]) for s in scenes]
    lengths[0] += HOOK_SECONDS
    lengths[-1] += END_CARD_SECONDS
    return lengths


def promo_overlays(storyboard: dict, work: Path) -> list[tuple[Path, float, float]]:
    """훅 띠(0~1.5초), 장면 문구(그 장면 동안, 빈 문구는 뺀다), 끝 카드(마지막 2.5초) PNG와 시간 구간."""
    overlays = [(hook_title_png(storyboard["hook_title"], work / "hook.png"), 0.0, HOOK_SECONDS)]
    at = HOOK_SECONDS
    for i, scene in enumerate(storyboard["scenes"]):
        end = at + scene["seconds"]
        if scene["caption"].strip():
            center = CAPTION_TOP_CENTER if scene["caption_at"] == "top" else SUB_CENTER
            overlays.append((subtitle_png(scene["caption"], [], work / f"caption-{i}.png", center), at, end))
        at = end
    card = storyboard["end_card"]
    text = "\n".join(t for t in (card["title"], card["cta"]) if t.strip())
    overlays.append((end_card_png(text, work / "end.png"), at, at + END_CARD_SECONDS))
    return overlays


def _zoompan(motion: str, frames: int) -> str:
    """frames장 동안 확대(1.0↔1.12)하거나, 1.12배로 키운 채 화면 폭의 8%만큼 옮긴다."""
    p = f"on/{max(frames - 1, 1)}"
    zoom = {"zoom_in": f"1+{ZOOM}*{p}", "zoom_out": f"{1 + ZOOM}-{ZOOM}*{p}", "static": "1"}.get(motion, f"{1 + ZOOM}")
    x, y = "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"
    shift = f"{PAN}*iw*({p}-0.5)"
    if motion == "pan_right":
        x += f"+{shift}"
    elif motion == "pan_left":
        x += f"-{shift}"
    elif motion == "pan_down":
        y += f"+{shift}"
    elif motion == "pan_up":
        y += f"-{shift}"
    return f"zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS}"


def build_promo_command(storyboard: dict, frames: list[Path], overlays: list[tuple[Path, float, float]],
                        music: tuple[Path, float] | None, out: Path) -> list[str]:
    """frames[n-1]은 사진 n의 장면 화면. music은 (곡, 시작 초), 없으면 무음 트랙."""
    scenes = storyboard["scenes"]
    lengths = _lengths(scenes)
    total = sum(lengths)
    cmd = ["ffmpeg", "-v", "error", "-y", "-threads", THREADS]
    graph = []
    for i, (scene, length) in enumerate(zip(scenes, lengths)):
        cmd += ["-i", str(frames[scene["photo"] - 1])]
        shown = length + (FADE if i < len(scenes) - 1 else 0.0)  # 다음 장면과 겹치는 만큼 더 넣는다
        graph.append(f"[{i}:v]scale={2 * W}:{2 * H},{_zoompan(scene['motion'], round(shown * FPS))},"
                     f"setsar=1,format=yuv420p[s{i}]")
    last, at = "s0", 0.0
    for i in range(1, len(scenes)):
        at += lengths[i - 1]
        pad = "o0" if i == len(scenes) - 1 else f"x{i}"
        graph.append(f"[{last}][s{i}]xfade=transition=fade:duration={FADE}:offset={_num(at)}[{pad}]")
        last = pad
    if len(scenes) == 1:
        graph.append("[s0]null[o0]")
    for png, _, _ in overlays:
        cmd += ["-i", str(png)]
    graph = _finish(graph, overlays, len(scenes))
    audio = len(scenes) + len(overlays)
    if music:
        path, start = music
        cmd += ["-ss", _num(start), "-i", str(path)]
        graph.append(f"[{audio}:a]atrim=0:{_num(total)},asetpts=PTS-STARTPTS,"
                     f"loudnorm=I={LOUDNESS}:TP=-1.5:LRA=11,aresample=48000,"
                     f"afade=t=in:d={MUSIC_FADE_IN},afade=t=out:st={_num(total - MUSIC_FADE_OUT)}:d={MUSIC_FADE_OUT}"
                     f"[aout]")
    else:
        cmd += ["-f", "lavfi", "-t", _num(total), "-i", "anullsrc=r=48000:cl=stereo"]
        graph.append(f"[{audio}:a]anull[aout]")
    return cmd + ["-filter_complex", ";".join(graph), "-filter_complex_threads", THREADS,
                  "-map", "[vout]", "-map", "[aout]", *video_encoder(), "-b:v", "8M", "-r", str(FPS),
                  "-c:a", "aac", "-b:a", "192k", "-t", _num(total), "-movflags", "+faststart", str(out)]
