"""인스타 데모 릴스: 원본 빨리 훑기(기본 3초, 화면 가득) → CutPick 숏폼 → 마무리 카드(기본 3초), 1080x1920.

사용(저장소 루트): worker/.venv/bin/python devlog/scripts/demo_reel.py <원본> <숏폼 mp4> <출력 mp4> \
    --source-label "말 없는 10분 캠핑 영상" --credit "원본: ...\n주소 · CC BY 3.0 · CutPick으로 편집됨" [--mute-short]
    원본 훑기는 화면을 꽉 채우고(가운데를 잘라), 위에 큰 제목 테이프, 아래에 원본 길이 막대와 빨리 감는 재생 막대를 둔다.
    --strong <시작초> <끝초>를 주면 첫 화면을 바꾼다: 0초부터 그 원본 구간(숏폼의 가장 센 장면)을 화면 가득 STRONG_FULL초
    보이고, 이어서 위 절반은 원본 빨리 훑기·아래 절반은 그 장면으로 나눠 맞댄다(큰 제목은 가운데 이음매).
    --cuts <EDL json>을 주면 숏폼 칸을 숏폼 파일 대신 원본에서 그 EDL 구간(CutPick이 고른 장면)을 잘라 화면 가득 다시
    만든다(흐린 배경 위 좁은 띠로 보이지 않게, 전후 비교 릴스). 이때 숏폼 위에는 --pick-label 테이프와 길이 막대만 둔다.
    말 영상은 --pick-label "AI가 말을 듣고 고른" --pick-top 470 --pick-scale 0.72처럼 문구 상자를 훅 제목 아래 빈 띠로
    옮긴다. 배경음악은 넣지 않는다(2026-12-17 사용자 결정). 소리는 숏폼 소리(--mute-short면 없음)와 --voice로 준 음성
    wav(시작 초)에 장면 전환·끝 화면 효과음을 작게 섞어 −14 LUFS로 맞춘다(worker render.sfx).
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
from render import sfx  # noqa: E402
from render.reelstyle import BRAND, COBALT, COBALT_HI, INK, MARGIN, SOFT, TAPE_ALPHA, WHITE, fit, tape_block  # noqa: E402
from render.reelstyle import font as style_font  # noqa: E402

LOGO = ROOT / "frontend/app/icon.png"
W, H, FPS = 1080, 1920, 30
INTRO, OUTRO = 3.0, 3.0
DING_AFTER = 0.4  # whoosh(0.25초 앞부터 0.6초)가 거의 끝난 뒤
HOOK_Y = 560  # 원본 훑기 위 큰 제목 테이프 덩어리의 세로 가운데(인스타 위 UI 아래)
TRACK_Y = 1330  # 원본 길이 막대(인스타 아래 UI·설명 글보다 위)
TRACK_X0, TRACK_X1 = MARGIN, W - 180
TRACK = (51, 65, 85)
PANEL = INK + (TAPE_ALPHA,)  # 막대 뒤 잉크 판(테이프와 같은 불투명도, 어떤 화면 위에서도 읽히게)
HALF = H // 2  # 위아래 맞대기의 이음매
STRONG_FULL = 2.0  # 가장 센 장면을 화면 가득 보이는 길이(초), 그 뒤 위아래 맞대기. 첫 2초는 그 장면만(codex 지적, 2026-12-18)
SPLIT_TRACK_Y = 640  # 맞대기 위 절반 안 원본 길이 막대(이음매의 큰 제목 테이프보다 위)
LABEL = 48  # 화면 글자 최소 크기(px). 끝 화면 출처 표기(크레딧)만 예외로 작게 둔다
CREDIT = 28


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


def clock(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def timeline(d: ImageDraw.ImageDraw, y: int, source_seconds: float, short_seconds: float | None) -> None:
    """원본 길이 막대(회색)와 숏폼 길이 막대(강조색, 있으면)를 같은 축에. 아래 오른쪽에 원본 길이, 왼쪽에 숏폼 길이
    (화면 글자는 LABEL px 이상)."""
    x0, x1 = TRACK_X0, TRACK_X1
    d.rectangle((x0 - 30, y - 40, x1 + 30, y + 100), fill=PANEL)
    d.rectangle((x0, y, x1, y + 10), fill=TRACK)
    end = f"원본 {clock(source_seconds)}"
    d.text((x1 - font(LABEL).getlength(end), y + 26), end, font=font(LABEL), fill=SOFT)
    if short_seconds:
        width = max(16, round((x1 - x0) * short_seconds / max(source_seconds, short_seconds)))
        d.rectangle((x0, y - 5, x0 + width, y + 15), fill=COBALT)
        d.text((x0, y + 26), f"숏폼 {clock(short_seconds)}", font=font(LABEL), fill=WHITE)


def hook_tapes(d: ImageDraw.ImageDraw, text: str, center_y: float) -> None:
    """큰 제목: 잉크 테이프에 흰 글자, 숫자(분·초)는 밝은 파랑으로(두 줄까지)."""
    f, lines = fit(text, "display", W - MARGIN - 180, 2, 84, 56)

    def colorize(line: str):
        return [(part, COBALT_HI if any(c.isdigit() for c in part) else WHITE)
                for part in _split_keep(line)]

    tape_block(d, lines, f, MARGIN - 18, center_y, PANEL, colorize)


def _split_keep(line: str) -> list[str]:
    """띄어쓰기를 살려 낱말로 나눈다("5분 드론" -> ["5분", " ", "드론"])."""
    parts = []
    for k, word in enumerate(line.split(" ")):
        parts += ([" "] if k else []) + [word]
    return parts


def intro_overlay(label: str, path: Path, source_seconds: float = 0.0, intro: float = INTRO,
                  scan_seconds: float | None = None) -> None:
    """원본 훑기 위(화면 가득): 큰 제목 테이프, 아래 원본 길이 막대와 배속 표시(훑는 길이 scan_seconds 기준).
    재생 막대는 filter_graph가 움직인다."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    hook_tapes(d, label, HOOK_Y)
    if source_seconds:
        timeline(d, TRACK_Y, source_seconds, None)
        speed = f"{round((scan_seconds or source_seconds) / intro)}배속으로 훑는 중"
        tape_block(d, [speed], font(LABEL), TRACK_X0 - 30, TRACK_Y - 96, PANEL, lambda line: [(line, SOFT)])
    im.save(path)


def full_overlay(label: str, path: Path) -> None:
    """가장 센 장면을 화면 가득 보이는 첫 순간: 이음매 자리에 큰 제목 테이프만."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hook_tapes(ImageDraw.Draw(im), label, HALF)
    im.save(path)


def split_overlay(label: str, path: Path, source_seconds: float, short_seconds: float, scan_seconds: float,
                  scan_len: float) -> None:
    """위아래 맞대기: 위 절반(원본 빨리 훑기)에 원본 길이·배속 테이프와 길이 막대, 아래 절반(숏폼 장면)에 숏폼 길이
    테이프, 이음매에 큰 제목. 재생 막대는 filter_graph가 움직인다."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    top = f"원본 {clock(source_seconds)} · {round(scan_seconds / scan_len)}배속으로 훑는 중"
    tape_block(d, [top], font(LABEL), MARGIN - 18, 330, PANEL, lambda line: [(line, SOFT)])
    timeline(d, SPLIT_TRACK_Y, source_seconds, None)
    tape_block(d, [f"CutPick 숏폼 {clock(short_seconds)}"], font(LABEL), MARGIN - 18, HALF + 300, PANEL,
               lambda line: [(line, WHITE)])
    hook_tapes(d, label, HALF)
    im.save(path)


def playhead(path: Path) -> tuple[int, int]:
    """원본 길이 막대 위를 왼쪽부터 채워 가는 재생 막대 그림(왼쪽 반 강조색, 오른쪽 반 투명). (막대 폭, 높이).
    filter_graph가 오른쪽 끝에서 왼쪽으로 창을 옮겨 자른다."""
    width, height = TRACK_X1 - TRACK_X0, 20
    im = Image.new("RGBA", (2 * width, height), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((0, 0, width - 1, height), fill=COBALT + (255,))
    im.save(path)
    return width, height


def pick_overlay(seconds: float, pick_label: str, path: Path, source_seconds: float = 0.0) -> None:
    """화면 가득한 숏폼 위: 위에 고른 방법 테이프, 아래 원본 대비 길이 막대(가로 띠·판 없이)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f, lines = fit(pick_label, "display", W - MARGIN - 180, 2, 64, LABEL)
    tape_block(d, lines, f, MARGIN - 18, 372, PANEL, lambda line: [(line, WHITE)])
    if source_seconds:
        timeline(d, TRACK_Y, source_seconds, seconds)
    im.save(path)


HEAD_TOP = 150  # 숏폼 위 머리판이 덮기 시작하는 높이(숏폼 훅 띠 160~460을 덮는다)


def short_overlay(seconds: float, pick_label: str, top: int, scale: float, path: Path,
                  result: str = "예고편", source_seconds: float = 0.0) -> None:
    """숏폼 위 머리판: 잉크 판에 고른 방법, 길이, 원본 대비 길이 막대. top이 숏폼 훅 띠 안이면 판이 훅 띠를 다 덮는다."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    small, big = font(max(LABEL, round(36 * scale))), style_font("display", round(76 * scale))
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
    d.text((MARGIN, y + 110), "@cutpick.devlog", font=style_font("mono", LABEL), fill=BRAND)
    d.line((MARGIN, 1172, W - 180, 1172), fill=(51, 65, 85), width=2)
    d.multiline_text((MARGIN, 1200), wrap(credit, CREDIT, W - MARGIN - 180), font=font(CREDIT), fill=SOFT, spacing=12)
    im.save(path)


def filter_graph(dur: float, short_len: float, blur_intro: bool, mute_short: bool, intro: float = INTRO,
                 outro: float = OUTRO, voices: list[float] = (), bar: tuple[int, int] | None = None,
                 strong: bool = False, changes: list[float] = ()) -> str:
    """ffmpeg 그래프. 입력 0 원본(훑을 구간), 1 숏폼, 2~4 겹칠 그림, 5 무음, 6 재생 막대 그림(bar가 있으면),
    strong이면 7 가장 센 장면(원본 구간)·8 첫 순간 그림, 그 뒤 음성 wav(voices는 그 시작 초).
    mute_short면 숏폼 소리를 빼고 무음(효과음은 뒤에 섞는다). strong이면 bar가 있어야 한다.
    changes는 숏폼 위 그림을 바꿀 시각(숏폼 안 초)이고, 그 그림들은 음성 뒤 입력이다(앞 그림은 다음 시각까지만 보인다)."""
    total = intro + short_len + outro
    scan = intro - STRONG_FULL if strong else intro  # 원본을 훑는 길이
    rate = scan * FPS / dur  # 원본을 scan초에 고르게 훑는다
    if mute_short:
        audio = f"[5:a]atrim=duration={total}[base]"
    else:
        audio = (f"[1:a]aresample=48000,adelay={int(intro * 1000)}:all=1,apad,"
                 f"aformat=channel_layouts=stereo,atrim=duration={total}[base]")
    first = (7 if bar else 6) + (2 if strong else 0)
    if voices:
        audio += "".join(f";[{first + k}:a]aresample=48000,aformat=channel_layouts=stereo,"
                         f"adelay={round(at * 1000)}:all=1[v{k}]" for k, at in enumerate(voices))
        audio += (";[base]" + "".join(f"[v{k}]" for k in range(len(voices)))
                  + f"amix=inputs={len(voices) + 1}:normalize=0:duration=first,atrim=duration={total}[a]")
    else:
        audio += ";[base]anull[a]"
    blur = ",boxblur=10" if blur_intro else ""
    track_y = SPLIT_TRACK_Y if strong else TRACK_Y
    if strong:
        fill = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1"
        half = f"scale={W}:{HALF}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{HALF},setsar=1"
        head = (f"[7:v]fps={FPS},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={intro},split[s1][s2];"
                f"[s1]trim=duration={STRONG_FULL},setpts=PTS-STARTPTS,{fill}{blur}[sf];"
                f"[sf][8:v]overlay=0:0,setsar=1,format=yuv420p[ifull];"
                f"[s2]trim=start={STRONG_FULL}:duration={scan},setpts=PTS-STARTPTS,{half}{blur}[bot];"
                f"[0:v]fps={rate:.6f},settb=1/{FPS},setpts=N,{half}{blur},trim=duration={scan},fps={FPS},"
                f"pad={W}:{H}:0:0[top];[top][bot]overlay=0:{HALF}[sp];[sp][2:v]overlay=0:0[io];")
    else:
        head = (f"[0:v]fps={rate:.6f},settb=1/{FPS},setpts=N,scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},setsar=1{blur},trim=duration={intro},fps={FPS}[ib];"
                f"[ib][2:v]overlay=0:0[io];")
    out = "iscan" if strong else "intro"
    if bar:
        width, height = bar
        head += (f"[6:v]loop=-1:1,fps={FPS},trim=duration={scan},"
                 f"crop={width}:{height}:'{width}*(1-min(t/{scan},1))':0[bar];"
                 f"[io][bar]overlay={TRACK_X0}:{track_y - (height - 10) // 2}:eof_action=pass,"
                 f"setsar=1,format=yuv420p[{out}];")
    else:
        head += f"[io]setsar=1,format=yuv420p[{out}];"
    if strong:
        head += "[ifull][iscan]concat=n=2:v=1:a=0[intro];"
    return (
        head
        + f"[1:v]fps={FPS},scale={W}:{H},setsar=1[sv];" + short_overlays(first + len(voices), changes)
        + f"[4:v]loop=-1:1,trim=duration={outro},fps={FPS},setsar=1,format=yuv420p[outro];"
        f"[intro][short][outro]concat=n=3:v=1:a=0[v];"
        f"{audio}"
    )


def short_overlays(start: int, changes: list[float]) -> str:
    """숏폼 위 그림 잇기: 입력 3은 첫 시각(changes[0])까지, 입력 start+k는 changes[k]부터 다음 시각까지."""
    if not changes:
        return "[sv][3:v]overlay=0:0,format=yuv420p[short];"
    bounds = list(changes) + [None]
    out = f"[sv][3:v]overlay=0:0:enable='lt(t,{changes[0]:.3f})'[p0];"
    for k, at in enumerate(changes):
        end = bounds[k + 1]
        when = f"gte(t,{at:.3f})" if end is None else f"between(t,{at:.3f},{end - 0.001:.3f})"
        out += f"[p{k}][{start + k}:v]overlay=0:0:enable='{when}'[p{k + 1}];"
    return out + f"[p{len(changes)}]format=yuv420p[short];"


def recut_command(source: Path, cuts: list[dict], out: Path) -> list[str]:
    """원본에서 EDL 구간(CutPick이 고른 장면)을 잘라 화면 가득(가운데를 잘라) 1080x1920으로 잇는다. 소리는 없다."""
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for c in cuts:
        cmd += ["-ss", f"{c['start']:.3f}", "-t", f"{c['end'] - c['start']:.3f}", "-i", str(source)]
    parts = [f"[{k}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},"
             f"setsar=1,setpts=PTS-STARTPTS[c{k}]" for k in range(len(cuts))]
    graph = ";".join(parts) + ";" + "".join(f"[c{k}]" for k in range(len(cuts))) + f"concat=n={len(cuts)}:v=1:a=0[v]"
    return cmd + ["-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
                  "-pix_fmt", "yuv420p", str(out)]


def cues(short_len: float, intro: float = INTRO, outro: float = OUTRO, split: bool = False) -> list[tuple[str, float]]:
    """(split이면 첫 순간 → 위아래 맞대기,) 훑기 → 숏폼, 숏폼 → 마무리 카드 전환에 whoosh, 마무리 카드가 자리 잡은 뒤
    (DING_AFTER초) ding. 같은 시각에 두면 whoosh와 ding이 겹쳐 뭉개진다."""
    end = intro + short_len
    return sfx.cues(([STRONG_FULL] if split else []) + [intro, end], end + DING_AFTER, end + outro)


def probe_seconds(path: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(path)], capture_output=True, text=True, check=True).stdout)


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
    p.add_argument("--cuts", type=Path, help="EDL json: 숏폼 칸을 원본의 이 구간들로 화면 가득 다시 만든다(소리 없음)")
    p.add_argument("--intro", type=float, default=INTRO, help="원본 훑기 길이(초)")
    p.add_argument("--outro-seconds", type=float, default=OUTRO, help="마무리 카드 길이(초)")
    p.add_argument("--voice", nargs=2, action="append", default=[], metavar=("WAV", "시작초"),
                   help="음성 wav와 영상 안 시작 시각(여러 번)")
    p.add_argument("--pick-change", nargs=2, action="append", default=[], metavar=("문구", "숏폼안초"),
                   help="숏폼 위 테이프 문구를 그 시각부터 바꾼다(가운데 음성과 맞추기, --cuts일 때, 여러 번)")
    p.add_argument("--strong", nargs=2, type=float, metavar=("시작초", "끝초"),
                   help="0초에 화면 가득 보이고 위아래 맞대기 아래에 둘 원본 구간(숏폼의 가장 센 장면)")
    p.add_argument("--scan", nargs=2, type=float, metavar=("시작초", "끝초"),
                   help="원본에서 훑을 구간(제목·제작자 이름 같은 글자가 나오는 앞뒤를 뺀다). 길이 막대는 원본 전체 길이")
    a = p.parse_args()
    dur = probe_seconds(a.source)
    scan_from, scan_to = a.scan or (0.0, dur)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        short = a.short
        if a.cuts:
            cuts = json.loads(a.cuts.read_text(encoding="utf-8"))["cuts"]
            short = t / "recut.mp4"
            subprocess.run(recut_command(a.source, cuts, short), check=True)
        short_len = probe_seconds(short)
        mute = a.mute_short or bool(a.cuts)
        if a.strong:
            if a.intro <= STRONG_FULL:
                raise SystemExit(f"--intro({a.intro})가 가장 센 장면 길이 {STRONG_FULL}초보다 길어야 맞대기를 보인다")
            split_overlay(a.source_label, t / "intro.png", dur, short_len, scan_to - scan_from, a.intro - STRONG_FULL)
            full_overlay(a.source_label, t / "full.png")
        else:
            intro_overlay(a.source_label, t / "intro.png", dur, a.intro, scan_to - scan_from)
        bar = playhead(t / "bar.png")
        if a.cuts:
            pick_overlay(short_len, a.pick_label, t / "short.png", dur)
            for k, (text, _) in enumerate(a.pick_change):
                pick_overlay(short_len, text, t / f"short-{k}.png", dur)
        else:
            short_overlay(short_len, a.pick_label, a.pick_top, a.pick_scale, t / "short.png", a.result_label, dur)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.6", "-i", str(short), "-frames:v", "1",
                        str(t / "last.png")], check=True)
        outro_card(t / "last.png", a.credit, t / "outro.png", tuple(a.outro))
        total = a.intro + short_len + a.outro_seconds
        graph = filter_graph(scan_to - scan_from, short_len, a.blur_intro, mute, a.intro, a.outro_seconds,
                             [float(start) for _, start in a.voice], bar, bool(a.strong),
                             [float(at) for _, at in a.pick_change] if a.cuts else [])
        changes = [arg for k in range(len(a.pick_change) if a.cuts else 0) for arg in ("-i", str(t / f"short-{k}.png"))]
        strong = (["-ss", f"{a.strong[0]:.3f}", "-t", f"{a.strong[1] - a.strong[0]:.3f}", "-i", str(a.source),
                   "-i", str(t / "full.png")] if a.strong else [])
        voices = [arg for wav, _ in a.voice for arg in ("-i", wav)]
        raw = t / "raw.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{scan_from:.3f}", "-t", f"{scan_to - scan_from:.3f}",
                        "-i", str(a.source), "-i", str(short),
                        "-i", str(t / "intro.png"), "-i", str(t / "short.png"), "-i", str(t / "outro.png"),
                        "-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=r=48000:cl=stereo",
                        "-i", str(t / "bar.png"), *strong, *voices, *changes,
                        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                        "-t", f"{total}", str(raw)], check=True)
        sfx.finish(raw, a.out, cues(short_len, a.intro, a.outro_seconds, bool(a.strong)), total,
                   bool(a.voice) or not mute)
    print(a.out)


if __name__ == "__main__":
    main()
