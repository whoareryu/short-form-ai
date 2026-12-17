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

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
from render import sfx  # noqa: E402
from render.reelstyle import BRAND, COBALT, DECK, INK, MARGIN, SOFT, WHITE, fit, tape_block  # noqa: E402
from render.reelstyle import font as style_font  # noqa: E402

LOGO = ROOT / "frontend/app/icon.png"
W, H, FPS = 1080, 1920, 30
INTRO, OUTRO = 4.0, 3.0
DING_AFTER = 0.4  # whoosh(0.25초 앞부터 0.6초)가 거의 끝난 뒤
SCAN_TOP, SCAN_H = 420, 760  # 원본 훑기 화면 자리(가운데를 잘라 크게)
TRACK_Y = SCAN_TOP + SCAN_H + 34  # 원본 길이 막대(원본 화면 바로 아래)
TRACK = (51, 65, 85)


def font(size: int):
    """보조 글자(Pretendard SemiBold, 없으면 ExtraBold)."""
    return style_font("text", size)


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


def tapes(d: ImageDraw.ImageDraw, text: str, role: str, size: int, center_y: float, bg, fg, x: int = MARGIN) -> None:
    """왼쪽 정렬 테이프 글자(두 줄까지, render.reelstyle과 같은 모양)."""
    f, lines = fit(text, role, W - 2 * MARGIN - 48, 2, size, 40)
    tape_block(d, lines, f, x - 24, center_y, bg, lambda line: [(line, fg)])


def clock(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def timeline(d: ImageDraw.ImageDraw, y: int, source_seconds: float, short_seconds: float | None) -> None:
    """원본 길이 막대(회색)와 숏폼 길이 막대(강조색, 있으면)를 같은 축에. 아래에 고정폭 시각."""
    x0, x1 = MARGIN, W - 180
    d.rectangle((x0, y, x1, y + 10), fill=TRACK)
    d.text((x0, y + 28), "0:00", font=style_font("mono", 30), fill=SOFT)
    end = f"원본 {clock(source_seconds)}"
    d.text((x1 - font(30).getlength(end), y + 26), end, font=font(30), fill=SOFT)
    if short_seconds:
        width = max(16, round((x1 - x0) * short_seconds / max(source_seconds, short_seconds)))
        d.rectangle((x0, y - 5, x0 + width, y + 15), fill=COBALT)
        mark = f"숏폼 {clock(short_seconds)}"
        d.text((x0 + width + 24, y + 26), mark, font=font(30), fill=WHITE)


def intro_overlay(label: str, path: Path, source_seconds: float = 0.0) -> None:
    """원본 훑기 위: 원본 화면 위 어두운 칸에 큰 제목(흰 글자), 아래 원본 길이 막대와 질문 테이프."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f, lines = fit(label, "display", W - MARGIN - 180, 2, 76, 52)
    top, bottom = f.getbbox("한Ag")[1], f.getbbox("한Ag")[3]
    step = round((bottom - top) * 1.2)
    y = max(280, SCAN_TOP - 40 - (step * (len(lines) - 1) + bottom - top))
    for line in lines:
        d.text((MARGIN, y - top), line, font=f, fill=WHITE)
        y += step
    if source_seconds:
        timeline(d, TRACK_Y, source_seconds, None)
    tapes(d, "CutPick에 넣으면?", "display", 60, TRACK_Y + 150, COBALT + (255,), WHITE)
    im.save(path)


HEAD_TOP = 150  # 숏폼 위 머리판이 덮기 시작하는 높이(숏폼 훅 띠 160~460을 덮는다)


def short_overlay(seconds: float, pick_label: str, top: int, scale: float, path: Path,
                  result: str = "예고편", source_seconds: float = 0.0) -> None:
    """숏폼 위 머리판: 잉크 판에 고른 방법, 길이, 원본 대비 길이 막대. top이 숏폼 훅 띠 안이면 판이 훅 띠를 다 덮는다."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    small, big = font(round(36 * scale)), style_font("display", round(76 * scale))
    gap = round(18 * scale)
    track = round(72 * scale) if source_seconds else 0
    height = small.size + gap + big.size + (gap + track if track else 0)
    pad = round(30 * scale)
    d.rectangle((0, HEAD_TOP if top <= 460 else top - pad, W, top + height + pad), fill=INK + (240,))
    d.text((MARGIN, top - small.getbbox("한")[1]), pick_label, font=small, fill=SOFT)
    y = top + small.size + gap
    d.text((MARGIN, y - big.getbbox("한")[1]), f"{round(seconds)}초 {result}", font=big, fill=WHITE)
    if source_seconds:
        timeline(d, y + big.size + gap + round(8 * scale), source_seconds, seconds)
    im.save(path)


def outro_card(last_frame: Path, credit: str, path: Path,
               lines: tuple[str, str] = ("긴 영상 하나만 올리세요", "숏츠는 CutPick이 만들어요")) -> None:
    im = Image.new("RGB", (W, H), INK)
    logo = Image.open(LOGO).convert("RGBA").resize((128, 128), Image.LANCZOS)
    im.paste(logo, (MARGIN, 480), logo)
    d = ImageDraw.Draw(im)
    d.rectangle((MARGIN, 650, MARGIN + 64, 655), fill=COBALT)
    f, ls = fit(lines[0], "display", W - 2 * MARGIN, 2, 84, 56)
    y = 700
    for line in ls:
        d.text((MARGIN, y - f.getbbox("한")[1]), line, font=f, fill=WHITE)
        y += round(f.size * 1.25)
    y += 16
    d.text((MARGIN, y - font(48).getbbox("한")[1]), lines[1], font=font(48), fill=SOFT)
    d.text((MARGIN, y + 110), "@cutpick.devlog", font=style_font("mono", 40), fill=BRAND)
    d.line((MARGIN, 1172, W - 180, 1172), fill=(51, 65, 85), width=2)
    d.multiline_text((MARGIN, 1200), wrap(credit, 28, W - MARGIN - 180), font=font(28), fill=SOFT, spacing=12)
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
        f"[0:v]fps={rate:.6f},settb=1/{FPS},setpts=N,scale={W}:{SCAN_H}:force_original_aspect_ratio=increase,"
        f"crop={W}:{SCAN_H},setsar=1{',boxblur=10' if blur_intro else ''}[src];"
        f"color=c=0x{DECK[0]:02X}{DECK[1]:02X}{DECK[2]:02X}:s={W}x{H}:r={FPS}[bg];"
        f"[bg][src]overlay=0:{SCAN_TOP}:shortest=1,trim=duration={INTRO},fps={FPS}[ib];"
        f"[ib][2:v]overlay=0:0,setsar=1,format=yuv420p[intro];"
        f"[1:v]fps={FPS},scale={W}:{H},setsar=1[sv];[sv][3:v]overlay=0:0,format=yuv420p[short];"
        f"[4:v]loop=-1:1,trim=duration={OUTRO},fps={FPS},setsar=1,format=yuv420p[outro];"
        f"[intro][short][outro]concat=n=3:v=1:a=0[v];"
        f"{audio}"
    )


def cues(short_len: float) -> list[tuple[str, float]]:
    """훑기 → 숏폼, 숏폼 → 마무리 카드 전환에 whoosh, 마무리 카드가 자리 잡은 뒤(DING_AFTER초) ding.
    같은 시각에 두면 whoosh와 ding이 겹쳐 뭉개진다."""
    end = INTRO + short_len
    return sfx.cues([INTRO, end], end + DING_AFTER, end + OUTRO)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("short", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--source-label", required=True)
    p.add_argument("--credit", required=True)
    p.add_argument("--pick-label", default="AI가 장면을 보고 고른")
    p.add_argument("--pick-top", type=int, default=300, help="숏폼 위 문구 상자의 위쪽 y(훅 제목을 피한다)")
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
        intro_overlay(a.source_label, t / "intro.png", dur)
        short_overlay(short_len, a.pick_label, a.pick_top, a.pick_scale, t / "short.png", a.result_label, dur)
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
