"""인스타 데모 릴스 두 가지, 1080x1920.

1) 데모(기본): 원본 빨리 훑기(기본 3초, 화면 가득) → CutPick 숏폼 → 마무리 카드(기본 3초).
사용(저장소 루트): worker/.venv/bin/python devlog/scripts/demo_reel.py <원본> <숏폼 mp4> <출력 mp4> \
    --source-label "말 없는 10분 캠핑 영상" --credit "원본: ...\n주소 · CC BY 3.0 · CutPick으로 편집됨" [--mute-short]
    원본 훑기는 화면을 꽉 채우고(가운데를 잘라), 위에 큰 제목 테이프, 아래에 원본 길이 막대와 빨리 감는 재생 막대를 둔다.
    말 영상은 --pick-label "AI가 말을 듣고 고른" --pick-top 470 --pick-scale 0.72처럼 문구 상자를 훅 제목 아래 빈 띠로
    옮긴다.
2) 전후 비교(--segments <json>, 숏폼 인자는 쓰지 않는다): 영상 자체를 즐기게(2026-12-18 사용자 결정). 원본의 구간들
    ([{"start", "end"}], 시간 순)을 0.4초 크로스페이드로 잇고, 첫 TITLE초에만 무엇을 보는지 한 줄(--title), 끝에
    마무리 카드(--outro 두 줄과 --credit). 원본은 1.0배를 넘게 키우지 않는다(fit_filter): 화면을 못 채우면 흐린 배경
    위 가운데에 원본 크기로 둔다. 원본 소리는 쓰지 않는다. 장면 전환에 효과음을 넣지 않는다(2026-12-18 사용자 결정).
    --music <곡> <시작초>를 주면 배경음악을 깐다(음성이 없는 편, 2026-12-18 사용자 결정): 영상 길이에 맞춰 시작 지점을
    정하고(music_start) 앞 0.5초 페이드인, 끝 1.5초 페이드아웃. --voice도 주면(내레이션 편, 2026-12-20 사용자 결정)
    배경음악은 음성이 나오는 동안 사이드체인 압축으로 줄인다(덕킹, duck_mix).
데모는 배경음악을 넣지 않는다(2026-12-17 사용자 결정). 소리는 숏폼 소리(--mute-short면 없음)와 --voice로 준 음성 wav(시작
초)에 장면 전환·끝 화면 효과음을 작게 섞는다. 두 가지 모두 −14 LUFS로 맞춘다(worker render.sfx).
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
from render.reelstyle import (BRAND, COBALT, COBALT_HI, INK, MARGIN, RIGHT_SAFE, SOFT, TAPE_ALPHA, TAPE_PAD, WHITE,  # noqa: E402
                              fit, tape_block)
from render.safezone import SAFE_LEFT, SAFE_RIGHT  # noqa: E402
from render.reelstyle import font as style_font  # noqa: E402

LOGO = ROOT / "frontend/app/icon.png"
W, H, FPS = 1080, 1920, 30
INTRO, OUTRO = 3.0, 3.0
DING_AFTER = 0.4  # whoosh(0.25초 앞부터 0.6초)가 거의 끝난 뒤
HOOK_Y = 560  # 원본 훑기 위 큰 제목 테이프 덩어리의 세로 가운데(인스타 위 UI 아래)
TRACK_Y = 1330  # 원본 길이 막대(인스타 아래 UI·설명 글보다 위)
TRACK_X0, TRACK_X1 = SAFE_LEFT + 30, SAFE_RIGHT - 31  # 막대 뒤 잉크 판(양옆 30, 끝 화소 포함)이 안전 영역 안에 들게
TEXT_W = W - MARGIN - RIGHT_SAFE  # 글자 한 줄 폭(안전 영역 안)
TAPE_W = TEXT_W - 2 * TAPE_PAD[0]  # 테이프 글자 한 줄 폭(테이프가 안전 영역 안에 들게)
TRACK = (51, 65, 85)
PANEL = INK + (TAPE_ALPHA,)  # 막대 뒤 잉크 판(테이프와 같은 불투명도, 어떤 화면 위에서도 읽히게)
XFADE = 0.4  # 전후 비교 장면 사이 크로스페이드(초)
TITLE = 2.6  # 전후 비교 첫 한 줄이 떠 있는 길이(초), 그 뒤 TITLE_FADE초 동안 사라진다. 첫 2초를 덮는다
TITLE_FADE = 0.3
TITLE_Y = 330  # 첫 한 줄 테이프의 세로 가운데(인스타 위 UI 아래, 1080p 원본이면 흐린 배경 띠 안)
CRF = 18  # 전후 비교 최종 화질(1080x1920)
MUSIC_FADE_IN, MUSIC_FADE_OUT = 0.5, 1.5
DUCK = "sidechaincompress=threshold=0.02:ratio=12:attack=20:release=450"  # 음성 밑 배경음악 줄이기
# 음성과 같이 깔 때 배경음악을 먼저 낮추는 정도(배수, −18 dB). 곡이 음성보다 10 dB 넘게 커서(남산 견본: 음악 −13.8 dB,
# 음성 −21~−27 dB) 그대로 두면 전체를 −14 LUFS로 맞출 때 음성이 묻힌다. −12 dB에서는 음성 구간과 음악만 나오는 구간이
# 거의 같은 크기라 섞인 소리 받아쓰기가 "컷픽"을 "퍼픽"으로 적었다
MUSIC_UNDER = 0.125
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
    f, lines = fit(text, "display", TAPE_W, 2, 84, 56)

    def colorize(line: str):
        return [(part, COBALT_HI if any(c.isdigit() for c in part) else WHITE)
                for part in _split_keep(line)]

    tape_block(d, lines, f, MARGIN - TAPE_PAD[0], center_y, PANEL, colorize)


def _split_keep(line: str) -> list[str]:
    """띄어쓰기를 살려 낱말로 나눈다("5분 드론" -> ["5분", " ", "드론"])."""
    parts = []
    for k, word in enumerate(line.split(" ")):
        parts += ([" "] if k else []) + [word]
    return parts


def intro_overlay(label: str, path: Path, source_seconds: float = 0.0, intro: float = INTRO) -> None:
    """원본 훑기 위(화면 가득): 큰 제목 테이프, 아래 원본 길이 막대와 배속 표시.
    재생 막대는 filter_graph가 움직인다."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    hook_tapes(d, label, HOOK_Y)
    if source_seconds:
        timeline(d, TRACK_Y, source_seconds, None)
        speed = f"{round(source_seconds / intro)}배속으로 훑는 중"
        tape_block(d, [speed], font(LABEL), TRACK_X0 - 30, TRACK_Y - 96, PANEL, lambda line: [(line, SOFT)])
    im.save(path)


def playhead(path: Path) -> tuple[int, int]:
    """원본 길이 막대 위를 왼쪽부터 채워 가는 재생 막대 그림(왼쪽 반 강조색, 오른쪽 반 투명). (막대 폭, 높이).
    filter_graph가 오른쪽 끝에서 왼쪽으로 창을 옮겨 자른다."""
    width, height = TRACK_X1 - TRACK_X0, 20
    im = Image.new("RGBA", (2 * width, height), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((0, 0, width - 1, height), fill=COBALT + (255,))
    im.save(path)
    return width, height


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
    f, ls = fit(lines[0], "display", TEXT_W, 2, 84, 56)
    y = 700
    for line in ls:
        d.text((MARGIN, y - f.getbbox("한")[1]), line, font=f, fill=WHITE)
        y += round(f.size * 1.25)
    y += 16
    d.text((MARGIN, y - font(48).getbbox("한")[1]), lines[1], font=font(48), fill=SOFT)
    d.text((MARGIN, y + 110), "@cutpick.ai", font=style_font("mono", LABEL), fill=BRAND)
    d.line((MARGIN, 1172, SAFE_RIGHT - 1, 1172), fill=(51, 65, 85), width=2)
    d.multiline_text((MARGIN, 1200), wrap(credit, CREDIT, TEXT_W), font=font(CREDIT), fill=SOFT, spacing=12)
    im.save(path)


def filter_graph(dur: float, short_len: float, blur_intro: bool, mute_short: bool, intro: float = INTRO,
                 outro: float = OUTRO, voices: list[float] = (), bar: tuple[int, int] | None = None) -> str:
    """ffmpeg 그래프. 입력 0 원본(훑을 구간), 1 숏폼, 2~4 겹칠 그림, 5 무음, 6 재생 막대 그림(bar가 있으면), 그 뒤 음성
    wav(voices는 그 시작 초). mute_short면 숏폼 소리를 빼고 무음(효과음은 뒤에 섞는다)."""
    total = intro + short_len + outro
    rate = intro * FPS / dur  # 원본을 intro초에 고르게 훑는다
    if mute_short:
        audio = f"[5:a]atrim=duration={total}[base]"
    else:
        audio = (f"[1:a]aresample=48000,adelay={int(intro * 1000)}:all=1,apad,"
                 f"aformat=channel_layouts=stereo,atrim=duration={total}[base]")
    audio += voice_mix(7 if bar else 6, voices, total)
    blur = ",boxblur=10" if blur_intro else ""
    head = (f"[0:v]fps={rate:.6f},settb=1/{FPS},setpts=N,scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},setsar=1{blur},trim=duration={intro},fps={FPS}[ib];"
            f"[ib][2:v]overlay=0:0[io];")
    if bar:
        width, height = bar
        head += (f"[6:v]loop=-1:1,fps={FPS},trim=duration={intro},"
                 f"crop={width}:{height}:'{width}*(1-min(t/{intro},1))':0[bar];"
                 f"[io][bar]overlay={TRACK_X0}:{TRACK_Y - (height - 10) // 2}:eof_action=pass,"
                 f"setsar=1,format=yuv420p[intro];")
    else:
        head += "[io]setsar=1,format=yuv420p[intro];"
    return (
        head
        + f"[1:v]fps={FPS},scale={W}:{H},setsar=1[sv];[sv][3:v]overlay=0:0,format=yuv420p[short];"
        f"[4:v]loop=-1:1,trim=duration={outro},fps={FPS},setsar=1,format=yuv420p[outro];"
        f"[intro][short][outro]concat=n=3:v=1:a=0[v];"
        f"{audio}"
    )


def voice_mix(first: int, voices: list[float], total: float) -> str:
    """[base] 소리에 입력 first부터의 음성 wav를 그 시작 초에 얹어 [a]로."""
    if not voices:
        return ";[base]anull[a]"
    out = "".join(f";[{first + k}:a]aresample=48000,aformat=channel_layouts=stereo,"
                  f"adelay={round(at * 1000)}:all=1[v{k}]" for k, at in enumerate(voices))
    return (out + ";[base]" + "".join(f"[v{k}]" for k in range(len(voices)))
            + f"amix=inputs={len(voices) + 1}:normalize=0:duration=first,atrim=duration={total}[a]")


def duck_mix(first: int, voices: list[float], total: float) -> str:
    """[base](배경음악)를 MUSIC_UNDER로 낮추고 음성이 나오는 동안 더 줄여(DUCK, 음성을 옆사슬로) 그 위에 음성을 얹어 [a]로."""
    out = "".join(f";[{first + k}:a]aresample=48000,aformat=channel_layouts=stereo,"
                  f"adelay={round(at * 1000)}:all=1[v{k}]" for k, at in enumerate(voices))
    joined = "".join(f"[v{k}]" for k in range(len(voices)))
    mixed = f"amix=inputs={len(voices)}:normalize=0:duration=longest," if len(voices) > 1 else ""
    return (out + f";{joined}{mixed}apad=whole_dur={total},asplit=2[vm][vs];[base]volume={MUSIC_UNDER}[bed];"
            f"[bed][vs]{DUCK}[duck];"
            f"[duck][vm]amix=inputs=2:normalize=0:duration=first,atrim=duration={total}[a]")


def fit_filter(width: int, height: int, src: str, out: str) -> str:
    """원본(width x height)을 1080x1920에 1.0배 이하로 놓는 그래프 조각. 화면을 채우는 배율이 1.0 이하면 채워
    가운데를 자르고, 넘으면(예: 1080p 가로 영상은 1.9배) 원본 크기 그대로 가운데에 두고 둘레를 같은 화면을 크게
    흐린 배경으로 채운다(확대해 흐려지는 것은 배경뿐)."""
    k = min(1.0, max(W / width, H / height))
    sw, sh = 2 * round(width * k / 2), 2 * round(height * k / 2)
    fg = f"scale={sw}:{sh}:flags=lanczos,crop={min(sw, W)}:{min(sh, H)},setsar=1"
    if sw >= W and sh >= H:
        return f"{src}{fg}[{out}]"
    bg = (f"scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},boxblur=12:2,"
          f"eq=brightness=-0.06,scale={W}:{H},setsar=1")
    return (f"{src}split[{out}b][{out}f];[{out}b]{bg}[{out}bg];[{out}f]{fg}[{out}fg];"
            f"[{out}bg][{out}fg]overlay=(W-w)/2:(H-h)/2,setsar=1[{out}]")


def offsets(lengths: list[float], xfade: float = XFADE) -> list[float]:
    """크로스페이드로 이을 때 둘째 장면부터 각 장면이 시작하는 시각(앞 장면과 겹치기 시작하는 초)."""
    return [round(sum(lengths[:k]) - k * xfade, 3) for k in range(1, len(lengths))]


def body_seconds(lengths: list[float], xfade: float = XFADE) -> float:
    return round(sum(lengths) - xfade * (len(lengths) - 1), 3)


def story_graph(lengths: list[float], size: tuple[int, int], outro: float, voices: list[float] = (),
                xfade: float = XFADE, music: bool = False) -> str:
    """전후 비교 그래프. 입력 0..n-1 원본 구간, n 첫 한 줄 그림, n+1 마무리 카드, n+2 무음(music이면 배경음악,
    시작 지점에서 잘라 넣은 것), 그 뒤 음성 wav. 배경음악과 음성이 같이 있으면 음성 밑에서 배경음악을 줄인다.
    원본 크기에서 크로스페이드로 이은 뒤 한 번만 화면에 맞추고(fit_filter), 첫 한 줄을 TITLE초 뒤 사라지게 얹고,
    마무리 카드를 붙인다."""
    n = len(lengths)
    body = body_seconds(lengths, xfade)
    total = body + outro
    parts = [f"[{k}:v]fps={FPS},setpts=PTS-STARTPTS,settb=AVTB,format=yuv420p,setsar=1[c{k}]" for k in range(n)]
    last = "c0"
    for k, at in enumerate(offsets(lengths, xfade), 1):
        parts.append(f"[{last}][c{k}]xfade=transition=fade:duration={xfade}:offset={at}[x{k}]")
        last = f"x{k}"
    parts.append(fit_filter(*size, f"[{last}]", "fit"))
    parts.append(f"[{n}:v]loop=-1:1,fps={FPS},trim=duration={TITLE + TITLE_FADE},format=rgba,"
                 f"fade=t=out:st={TITLE}:d={TITLE_FADE}:alpha=1[tt]")
    parts.append(f"[fit][tt]overlay=0:0:eof_action=pass,trim=duration={body},format=yuv420p[main]")
    parts.append(f"[{n + 1}:v]loop=-1:1,trim=duration={outro},fps={FPS},setsar=1,format=yuv420p[outro]")
    parts.append("[main][outro]concat=n=2:v=1:a=0[v]")
    fades = (f",afade=t=in:d={MUSIC_FADE_IN},afade=t=out:st={round(total - MUSIC_FADE_OUT, 3)}:d={MUSIC_FADE_OUT}"
             if music else "")
    base = (f"[{n + 2}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={total},asetpts=PTS-STARTPTS"
            f"{fades}[base]")
    mix = duck_mix if music and voices else voice_mix
    return ";".join(parts) + ";" + base + mix(n + 3, voices, total)


def music_start(track_seconds: float, start: float, total: float) -> float:
    """곡의 시작 초: 정해 둔 시작(곡 앞 빈 부분을 건너뛴 자리)에서 영상 길이만큼 남으면 그대로, 모자라면 곡 끝에서
    영상 길이만큼 앞(짧은 곡은 0초부터, 모자란 만큼은 반복해 잇는다)."""
    return round(max(0.0, min(start, track_seconds - total)), 3)


def title_overlay(text: str, path: Path) -> None:
    """전후 비교 첫 화면 한 줄(무엇을 보는지): 위쪽 잉크 테이프."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f, lines = fit(text, "display", TAPE_W, 2, 72, 56)
    tape_block(ImageDraw.Draw(im), lines, f, MARGIN - TAPE_PAD[0], TITLE_Y, PANEL, lambda line: [(line, WHITE)])
    im.save(path)


def probe_size(path: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout
    w, h = out.strip().split(",")[:2]
    return int(w), int(h)


def story(a) -> None:
    segments = json.loads(a.segments.read_text(encoding="utf-8"))
    lengths = [round(s["end"] - s["start"], 3) for s in segments]
    total = body_seconds(lengths) + a.outro_seconds
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        title_overlay(a.title, t / "title.png")
        outro_card(t / "title.png", a.credit, t / "outro.png", tuple(a.outro))
        ins = [arg for s, n in zip(segments, lengths) for arg in ("-ss", f"{s['start']:.3f}", "-t", f"{n:.3f}",
                                                                  "-i", str(a.source))]
        voices = [arg for wav, _ in a.voice for arg in ("-i", wav)]
        graph = story_graph(lengths, probe_size(a.source), a.outro_seconds, [float(at) for _, at in a.voice],
                            music=bool(a.music))
        if a.music:
            track, start = Path(a.music[0]), float(a.music[1])
            at = music_start(probe_seconds(track), start, total)
            bed = ["-stream_loop", "-1", "-ss", f"{at:.3f}", "-i", str(track)]
        else:
            bed = ["-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=r=48000:cl=stereo"]
        raw = t / "raw.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", str(t / "title.png"), "-i", str(t / "outro.png"),
                        *bed, *voices,
                        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "slow", "-crf", str(CRF), "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                        "-t", f"{total}", str(raw)], check=True)
        sfx.finish(raw, a.out, [], total, bool(a.voice or a.music))  # 효과음 없이 음악·음성만 −14 LUFS로


def cues(short_len: float, intro: float = INTRO, outro: float = OUTRO) -> list[tuple[str, float]]:
    """훑기 → 숏폼, 숏폼 → 마무리 카드 전환에 whoosh, 마무리 카드가 자리 잡은 뒤(DING_AFTER초) ding. 같은 시각에 두면
    whoosh와 ding이 겹쳐 뭉개진다."""
    end = intro + short_len
    return sfx.cues([intro, end], end + DING_AFTER, end + outro)


def probe_seconds(path: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(path)], capture_output=True, text=True, check=True).stdout)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("short", type=Path, help="CutPick 숏폼(--segments면 쓰지 않는다)")
    p.add_argument("out", type=Path)
    p.add_argument("--source-label", help="원본 훑기 위 큰 제목(데모)")
    p.add_argument("--credit", required=True)
    p.add_argument("--pick-label", default="AI가 장면을 보고 고른")
    p.add_argument("--pick-top", type=int, default=300, help="숏폼 위 문구 상자의 위쪽 y(훅 제목을 피한다)")
    p.add_argument("--pick-scale", type=float, default=1.0)
    p.add_argument("--result-label", default="예고편", help="문구 상자 둘째 줄의 'N초' 뒤 낱말(사진 홍보 영상은 '홍보 영상')")
    p.add_argument("--outro", nargs=2, default=["긴 영상 하나만 올리세요", "숏츠는 CutPick이 만들어요"],
                   metavar=("큰줄", "작은줄"), help="마무리 카드 문구 두 줄")
    p.add_argument("--mute-short", action="store_true", help="숏폼 소리(원본 음악이 섞일 수 있다)를 빼고 효과음만")
    p.add_argument("--blur-intro", action="store_true", help="원본 훑기를 흐리게(사람 얼굴이 나오는 원본)")
    p.add_argument("--intro", type=float, default=INTRO, help="원본 훑기 길이(초)")
    p.add_argument("--outro-seconds", type=float, default=OUTRO, help="마무리 카드 길이(초)")
    p.add_argument("--voice", nargs=2, action="append", default=[], metavar=("WAV", "시작초"),
                   help="음성 wav와 영상 안 시작 시각(여러 번)")
    p.add_argument("--segments", type=Path, help='전후 비교: 원본 구간 json([{"start": 초, "end": 초}], 시간 순)')
    p.add_argument("--title", help="전후 비교 첫 화면 한 줄(무엇을 보는지)")
    p.add_argument("--music", nargs=2, metavar=("곡", "시작초"), help="전후 비교 배경음악(CC0)과 정해 둔 시작 초")
    a = p.parse_args()
    if a.segments:
        if not a.title:
            raise SystemExit("--segments에는 --title이 필요하다")
        story(a)
        print(a.out)
        return
    if not a.source_label:
        raise SystemExit("--source-label이 필요하다")
    dur = probe_seconds(a.source)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        short = a.short
        short_len = probe_seconds(short)
        intro_overlay(a.source_label, t / "intro.png", dur, a.intro)
        bar = playhead(t / "bar.png")
        short_overlay(short_len, a.pick_label, a.pick_top, a.pick_scale, t / "short.png", a.result_label, dur)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.6", "-i", str(short), "-frames:v", "1",
                        str(t / "last.png")], check=True)
        outro_card(t / "last.png", a.credit, t / "outro.png", tuple(a.outro))
        total = a.intro + short_len + a.outro_seconds
        graph = filter_graph(dur, short_len, a.blur_intro, a.mute_short, a.intro, a.outro_seconds,
                             [float(start) for _, start in a.voice], bar)
        voices = [arg for wav, _ in a.voice for arg in ("-i", wav)]
        raw = t / "raw.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a.source), "-i", str(short),
                        "-i", str(t / "intro.png"), "-i", str(t / "short.png"), "-i", str(t / "outro.png"),
                        "-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=r=48000:cl=stereo",
                        "-i", str(t / "bar.png"), *voices,
                        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                        "-t", f"{total}", str(raw)], check=True)
        sfx.finish(raw, a.out, cues(short_len, a.intro, a.outro_seconds), total, bool(a.voice) or not a.mute_short)
    print(a.out)


if __name__ == "__main__":
    main()
