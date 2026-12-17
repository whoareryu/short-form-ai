"""인스타 데모 릴스: 원본 빨리 훑기(4초) → CutPick 숏폼 → 마무리 카드(3초), 1080x1920.

사용(저장소 루트): worker/.venv/bin/python devlog/scripts/demo_reel.py <원본> <숏폼 mp4> <출력 mp4> \
    --source-label "말 없는 10분 캠핑 영상" --credit "원본: ... (CC BY)" [--mute-short]
    말 영상은 --pick-label "AI가 말을 듣고 고른" --pick-top 470 --pick-scale 0.72처럼 문구 상자를 훅 제목 아래 빈 띠로
    옮긴다. 배경음악은 넣지 않는다(2026-12-17 사용자 결정). 소리는 숏폼 소리(--mute-short면 없음)에 장면 전환·끝 화면
    효과음을 작게 섞어 −14 LUFS로 맞춘다(worker render.sfx).
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
from render import sfx  # noqa: E402
FONT = ROOT / "worker/assets/fonts/Pretendard-ExtraBold.otf"
LOGO = ROOT / "frontend/app/icon.png"
W, H, FPS = 1080, 1920, 30
INTRO, OUTRO = 4.0, 3.0
YELLOW, WHITE, SUB, BG = (242, 193, 78), (245, 245, 245), (190, 192, 200), (20, 21, 26)


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size)


def centered(d: ImageDraw.ImageDraw, y: int, text: str, size: int, fill, spacing: int = 18) -> int:
    f = font(size)
    box = d.multiline_textbbox((0, 0), text, font=f, spacing=spacing, align="center")
    d.multiline_text(((W - box[2]) // 2, y), text, font=f, fill=fill, spacing=spacing, align="center",
                     stroke_width=3, stroke_fill=(0, 0, 0))
    return y + box[3]


def wrap(text: str, size: int, width: int) -> str:
    """단어 단위로 끊어 한 줄이 width 픽셀을 넘지 않게 한다. 주어진 줄바꿈은 그대로 둔다."""
    f, lines = font(size), []
    for given in text.split("\n"):
        start = len(lines)
        for word in given.split(" "):
            if len(lines) > start and f.getlength(f"{lines[-1]} {word}") <= width:
                lines[-1] += f" {word}"
            else:
                lines.append(word)
    return "\n".join(lines)


def intro_overlay(label: str, path: Path) -> None:
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    centered(d, 330, label, 76, WHITE)
    centered(d, 1380, "CutPick에 넣으면?", 64, YELLOW)
    im.save(path)


def short_overlay(seconds: float, pick_label: str, top: int, scale: float, path: Path,
                  result: str = "예고편") -> None:
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = round(30 * scale)
    d.rounded_rectangle((60, top, W - 60, top + round(220 * scale)), radius=28, fill=(0, 0, 0, 150))
    y = centered(d, top + pad, pick_label, round(60 * scale), WHITE)
    centered(d, y + round(20 * scale), f"{round(seconds)}초 {result}", round(72 * scale), YELLOW)
    im.save(path)


def outro_card(last_frame: Path, credit: str, path: Path,
               lines: tuple[str, str] = ("긴 영상 하나만 올리세요", "숏츠는 CutPick이 만들어요")) -> None:
    bg = Image.open(last_frame).convert("RGB").resize((W, H)).filter(ImageFilter.GaussianBlur(40))
    im = Image.blend(bg, Image.new("RGB", (W, H), BG), 0.7)
    logo = Image.open(LOGO).convert("RGBA").resize((220, 220), Image.LANCZOS)
    im.paste(logo, ((W - 220) // 2, 560), logo)
    d = ImageDraw.Draw(im)
    y = centered(d, 860, lines[0], 70, WHITE)
    y = centered(d, y + 40, lines[1], 52, SUB)
    centered(d, y + 90, "@cutpick.devlog", 56, YELLOW)
    centered(d, 1660, wrap(credit, 30, W - 120), 30, SUB, spacing=10)
    im.save(path)


def filter_graph(dur: float, short_len: float, blur_intro: bool, mute_short: bool) -> str:
    """ffmpeg 그래프. 입력 0 원본, 1 숏폼, 2~4 겹칠 그림, 5 무음. mute_short면 숏폼 소리를 빼고 무음(효과음은 뒤에 섞는다)."""
    total = INTRO + short_len + OUTRO
    rate = INTRO * FPS / dur  # 원본을 INTRO초에 고르게 훑는다
    if mute_short:
        audio = f"[5:a]atrim=duration={total}[a]"
    else:
        audio = (f"[1:a]aresample=48000,adelay={int(INTRO * 1000)}:all=1,apad,"
                 f"aformat=channel_layouts=stereo,atrim=duration={total}[a]")
    return (
        f"[0:v]fps={rate:.6f},settb=1/{FPS},setpts=N,scale={W}:-2,setsar=1{',boxblur=10' if blur_intro else ''}[src];"
        f"[src]split[s1][s2];"
        f"[s1]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30,eq=brightness=-0.25[bg];"
        f"[bg][s2]overlay=(W-w)/2:(H-h)/2,trim=duration={INTRO},fps={FPS}[ib];"
        f"[ib][2:v]overlay=0:0,setsar=1,format=yuv420p[intro];"
        f"[1:v]fps={FPS},scale={W}:{H},setsar=1[sv];[sv][3:v]overlay=0:0,format=yuv420p[short];"
        f"[4:v]loop=-1:1,trim=duration={OUTRO},fps={FPS},setsar=1,format=yuv420p[outro];"
        f"[intro][short][outro]concat=n=3:v=1:a=0[v];"
        f"{audio}"
    )


def cues(short_len: float) -> list[tuple[str, float]]:
    """훑기 → 숏폼, 숏폼 → 마무리 카드 전환에 whoosh, 마무리 카드에 ding."""
    end = INTRO + short_len
    return sfx.cues([INTRO, end], end, end + OUTRO)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("short", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--source-label", required=True)
    p.add_argument("--credit", required=True)
    p.add_argument("--pick-label", default="AI가 장면을 보고 고른")
    p.add_argument("--pick-top", type=int, default=250, help="숏폼 위 문구 상자의 위쪽 y(훅 제목을 피한다)")
    p.add_argument("--pick-scale", type=float, default=1.0)
    p.add_argument("--result-label", default="예고편", help="문구 상자 둘째 줄의 'N초' 뒤 낱말(사진 홍보 영상은 '홍보 영상')")
    p.add_argument("--outro", nargs=2, default=["긴 영상 하나만 올리세요", "숏츠는 CutPick이 만들어요"],
                   metavar=("큰줄", "작은줄"), help="마무리 카드 문구 두 줄")
    p.add_argument("--mute-short", action="store_true", help="숏폼 소리(원본 음악이 섞일 수 있다)를 빼고 효과음만")
    p.add_argument("--blur-intro", action="store_true", help="원본 훑기를 흐리게(사람 얼굴이 나오는 원본)")
    a = p.parse_args()
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(a.source)], capture_output=True, text=True, check=True).stdout)
    short_len = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                      str(a.short)], capture_output=True, text=True, check=True).stdout)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        intro_overlay(a.source_label, t / "intro.png")
        short_overlay(short_len, a.pick_label, a.pick_top, a.pick_scale, t / "short.png", a.result_label)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.6", "-i", str(a.short), "-frames:v", "1",
                        str(t / "last.png")], check=True)
        outro_card(t / "last.png", a.credit, t / "outro.png", tuple(a.outro))
        total = INTRO + short_len + OUTRO
        graph = filter_graph(dur, short_len, a.blur_intro, a.mute_short)
        raw = t / "raw.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a.source), "-i", str(a.short),
                        "-i", str(t / "intro.png"), "-i", str(t / "short.png"), "-i", str(t / "outro.png"),
                        "-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=r=48000:cl=stereo",
                        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                        "-t", f"{total}", str(raw)], check=True)
        sfx.finish(raw, a.out, cues(short_len), total, not a.mute_short)
    print(a.out)


if __name__ == "__main__":
    main()
