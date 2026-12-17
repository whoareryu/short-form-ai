"""장면 한 장(1080×1920 PNG)을 Pillow로 만든다.

화면은 서비스와 같은 밝은 바탕(#F8FAFC)이다. 위에 훅(잉크 글자, 왼쪽 정렬), 가운데 무대(y 460~1280)에 화면 캡처·카드,
아래에 자막(잉크 글자, 강조 낱말은 강조색)을 둔다. 화면 캡처는 어두운 미리보기 바탕(#0B0F17) 위에 통째로 넣고
(docs/design/worker-mac-pipeline.md 5.1과 같은 자리), 같은 이미지를 흐려 깔지 않는다. 카드 무대는 잉크·강조색·밝은
바탕을 장면마다 바꿔 장면이 바뀐 것이 보이게 한다. 글꼴과 색은 worker의 render.reelstyle을 쓴다.
정지 화면이라 장면마다 한 번만 그리면 되고, FFmpeg는 장면을 잇고 음악만 붙인다.
"""

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from devlog.sources import Commit
from render.compose import FG_BOTTOM, FG_TOP
from render.overlays import W, H, _clean, _font
from render.reelstyle import (BRAND, COBALT, COBALT_HI, DECK, INK, LINE, MARGIN, MUTED, PAPER, RIGHT_SAFE, SOFT, TAPE_PAD,
                              WHITE, block_height, end_card_png, fit, font, tape_block)

FG_W, FG_H = W, FG_BOTTOM - FG_TOP  # 1080×820
YELLOW = BRAND  # 배지 글자 색(studio.variants와 같다)
ACCOUNT = "@cutpick.devlog"  # 개발 일지 인스타그램 계정(사용자 결정, 2026-12-11)
DARK_LINE = (51, 65, 85)  # 어두운 무대 위 가는 선
HOOK_TOP = 264  # 첫 장면 훅 첫 테이프 윗변(인스타 위 UI 아래, 두 줄이면 무대 바로 위에서 끝난다)
SHOT_W = 760  # 세로 화면 캡처는 이 폭으로 키워 위쪽부터 보여 준다(작은 UI 글자가 읽히게)
SUB_TOP = FG_BOTTOM + 52  # 자막 첫 줄 윗변


def _contain(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.contain(img, size, Image.Resampling.LANCZOS)


def place(img: Image.Image) -> Image.Image:
    """밝은 바탕 가운데 무대(훅 자리와 자막 영역 사이)에 이미지를 어두운 미리보기 바탕과 함께 통째로 둔다.

    우리가 만든 숏츠 화면(9:16, 1080×1920 또는 그 축소)은 그 숏츠의 훅 띠와 자막을 빼고 가운데 화면(1080×1920
    기준 y 460~1280)만 쓴다. 통째로 두면 작게 줄어 두 훅·자막이 겹쳐 보인다."""
    img = img.convert("RGB")
    w, h = img.size
    if w * H == h * W:
        img = img.crop((0, round(h * FG_TOP / H), w, round(h * FG_BOTTOM / H)))
    bg = Image.new("RGB", (W, H), PAPER)
    bg.paste(DECK, (0, FG_TOP, FG_W, FG_BOTTOM))
    if img.height > img.width:  # 세로 화면 캡처: 통째로 줄이면 글자가 안 읽혀 폭을 맞추고 위쪽(제목·핵심 UI)부터
        img = img.resize((SHOT_W, round(img.height * SHOT_W / img.width)), Image.Resampling.LANCZOS)
        img = img.crop((0, 0, SHOT_W, min(img.height, FG_H)))
    fg = _contain(img, (FG_W, FG_H))
    bg.paste(fg, ((W - fg.width) // 2, FG_TOP + (FG_H - fg.height) // 2))
    return bg


def _stage(color: tuple) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (FG_W, FG_H), color)
    return img, ImageDraw.Draw(img)


def _lines(draw: ImageDraw.ImageDraw, lines: list[str], f, x: float, y: float, fill, leading: float = 1.3) -> float:
    """왼쪽 정렬 여러 줄. y는 첫 줄 글자 윗변. 마지막 줄 아랫변을 돌려준다."""
    _, top, _, bottom = f.getbbox("한Ag")
    for line in lines:
        draw.text((x, y - top), line, font=f, fill=fill)
        y += round((bottom - top) * leading)
    return y - round((bottom - top) * (leading - 1))


def _block_height(f, n: int, leading: float = 1.3) -> int:
    _, top, _, bottom = f.getbbox("한Ag")
    return round((bottom - top) * leading) * (n - 1) + (bottom - top)


def text_card(text: str, number: int) -> Image.Image:
    """짧은 제목을 크게, 잉크 무대에 왼쪽 정렬. number(장면 번호)는 쓰지 않는다(호출 모양만 지킨다)."""
    img, draw = _stage(INK)
    f, lines = fit(_clean(text), "display", FG_W - 2 * MARGIN, 3, 112, 64)
    _lines(draw, lines, f, MARGIN, (FG_H - _block_height(f, len(lines), 1.25)) / 2, WHITE, 1.25)
    return img


def balance(text: str, size: int = 88, max_w: int = W - 120) -> str:
    """한 줄에 안 들어가는 훅 제목은 가운데에 가장 가까운 띄어쓰기에서 미리 나눠 두 줄 길이를 맞춘다.
    그냥 두면 앞줄을 꽉 채우고 마지막 낱말 하나만 다음 줄에 남는다."""
    text = " ".join(text.split())
    if "\n" in text or _font(size).getlength(text) <= max_w or " " not in text:
        return text
    spaces = [i for i, ch in enumerate(text) if ch == " "]
    cut = min(spaces, key=lambda i: abs(i - len(text) / 2))
    return text[:cut] + "\n" + text[cut + 1:]


def stats_card(commits: list[Commit], day_number: int) -> Image.Image:
    """오늘 숫자: 커밋·바뀐 파일·테스트 파일. 잉크 무대 위 장부처럼 이름은 왼쪽, 숫자(고정폭)는 오른쪽."""
    img, draw = _stage(INK)
    rows = [("작업 기록", len(commits)), ("바뀐 파일", sum(c.files for c in commits)),
            ("바뀐 테스트", sum(c.tests for c in commits))]
    _lines(draw, [f"{day_number}일차 오늘의 숫자"], font("text", 40), MARGIN, 72, SOFT)
    label, number = font("text", 56), font("mono", 120)
    top, row_h = 170, 200
    for i, (name, value) in enumerate(rows):
        y = top + i * row_h
        draw.line((MARGIN, y, FG_W - MARGIN, y), fill=DARK_LINE, width=2)
        _, nt, _, nb = number.getbbox("0")
        draw.text((FG_W - MARGIN - number.getlength(str(value)), y + (row_h - (nb - nt)) / 2 - nt), str(value),
                  font=number, fill=BRAND if i == 0 else WHITE)
        _, lt, _, lb = label.getbbox("한")
        draw.text((MARGIN, y + (row_h - (lb - lt)) / 2 - lt), name, font=label, fill=WHITE)
    return img


_PREFIX = re.compile(r"^\w+(\([^)]*\))?!?:\s*")


def log_card(commits: list[Commit]) -> Image.Image:
    """커밋 제목 목록을 작업 기록 화면처럼(어두운 미리보기 바탕, 시각은 고정폭). 많으면 마지막 몇 개와 남은 수."""
    img, draw = _stage(DECK)
    mono, small, text = font("mono", 36), font("text", 34), font("text", 42)
    draw.text((MARGIN, 52), "$ git log --today", font=font("mono", 32), fill=(148, 163, 184))
    show = commits[-7:]
    y = 128
    if len(commits) > len(show):
        draw.text((MARGIN, y), f"앞선 기록 {len(commits) - len(show)}개", font=small, fill=MUTED)
        y += 64
    for c in show:
        draw.line((MARGIN, y, FG_W - MARGIN, y), fill=(30, 41, 59), width=2)
        subject = _clean(_PREFIX.sub("", c.subject))
        _, tt, _, tb = text.getbbox("한")
        mid = y + 44
        draw.text((MARGIN, mid - (tb - tt) / 2 - mono.getbbox("0")[1] + 2), c.time, font=mono, fill=COBALT_HI)
        line, room = subject, FG_W - MARGIN - 220
        while line and text.getlength(line) > room:
            line = line[:-1]
        if line != subject:
            line = line.rstrip() + "…"
        draw.text((MARGIN + 150, mid - (tb - tt) / 2 - tt), line, font=text, fill=WHITE)
        y += 88
    return img


def _hook(img: Image.Image, hook: str) -> None:
    """첫 장면 훅: 잉크 테이프에 밝은 큰 글자, 왼쪽 정렬, 두 줄까지(사진 홍보 영상 훅과 같은 모양). 무대 바로 위."""
    f, lines = fit(_clean(hook), "display", W - MARGIN - RIGHT_SAFE - 2 * TAPE_PAD[0], 2, 72, 52)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    tape_block(ImageDraw.Draw(layer), lines, f, MARGIN - TAPE_PAD[0], HOOK_TOP + block_height(f, len(lines)) / 2,
               INK + (255,), lambda line: [(line, PAPER)])
    img.paste(layer, (0, 0), layer)


def _running_head(draw: ImageDraw.ImageDraw, hook: str) -> None:
    """둘째 장면부터: 같은 훅을 작은 머리 줄로(중간부터 본 사람도 주제를 안다). 무대 위 왼쪽, 잉크 글자."""
    f, lines = fit(_clean(hook), "text", W - MARGIN - RIGHT_SAFE, 2, 40, 32)
    _lines(draw, lines, f, MARGIN, FG_TOP - 36 - _block_height(f, len(lines), 1.35), INK, 1.35)


def _subtitle(draw: ImageDraw.ImageDraw, text: str, emphasis: list[str]) -> None:
    """자막: 무대 아래, 잉크 글자 왼쪽 정렬, 강조 낱말은 강조색(밝은 바탕이라 노랑 대신)."""
    from render.reelstyle import _emphasis

    clean = _clean(text)
    f, lines = fit(clean, "text", W - MARGIN - RIGHT_SAFE, 2, 60, 40)
    _, top, _, bottom = f.getbbox("한Ag")
    colorize = _emphasis(clean, emphasis, INK, COBALT)
    y = SUB_TOP
    for line in lines:
        x = MARGIN
        for part, color in colorize(line):
            draw.text((x, y - top), part, font=f, fill=color)
            x += f.getlength(part)
        y += round((bottom - top) * 1.4)


def scene_still(picture: Image.Image, hook: str, subtitle: str, emphasis: list[str], work: Path, name: str,
                lead: bool = False) -> Path:
    """장면 한 장: 밝은 바탕 + 가운데 무대 + 훅 + 자막. lead(첫 장면)면 큰 훅 테이프, 아니면 작은 머리 줄."""
    img = place(picture)
    if lead:
        _hook(img, hook)
    else:
        _running_head(ImageDraw.Draw(img), hook)
    if subtitle:
        _subtitle(ImageDraw.Draw(img), subtitle, emphasis)
    dest = work / f"{name}.png"
    img.save(dest)
    return dest


def end_still(last: Path, day_number: int, work: Path) -> Path:
    """마지막 안내 화면: 잉크 단색에 'N일차', 'CutPick 개발 일지', 계정 이름(last는 호출 모양만 지킨다)."""
    img = Image.new("RGBA", (W, H), INK + (255,))
    with Image.open(end_card_png(f"{day_number}일차", "CutPick 개발 일지", work / "end-card.png", ACCOUNT)) as card:
        img.alpha_composite(card.convert("RGBA"))
    dest = work / "end.png"
    img.convert("RGB").save(dest)
    return dest


def _arrow_down(draw: ImageDraw.ImageDraw, x: int, y0: int, y1: int) -> None:
    draw.line((x, y0, x, y1), fill=COBALT, width=4)
    draw.line((x - 14, y1 - 14, x, y1, x + 14, y1 - 14), fill=COBALT, width=4, joint="curve")


def explain_card(kind: str, title: str, items: list[str], number: int) -> Image.Image:
    """그날 변화를 그림으로: before_after(위 전·아래 후), steps(번호 목록), points(표시 목록).
    밝은 바탕 무대(위아래 가는 선), 제목과 글은 왼쪽 정렬."""
    img, draw = _stage(PAPER)
    draw.line((0, 1, FG_W, 1), fill=LINE, width=2)
    draw.line((0, FG_H - 2, FG_W, FG_H - 2), fill=LINE, width=2)
    head, lines = fit(_clean(title), "display", FG_W - 2 * MARGIN, 1, 60, 40)
    _lines(draw, lines, head, MARGIN, 52, INK)
    top, bottom, left, right = 160, FG_H - 48, MARGIN, FG_W - MARGIN
    body = font("text", 30)
    if kind == "before_after":
        h = (bottom - top - 80) // 2
        for k, (tag, text, y0) in enumerate([("전", items[0], top), ("후", items[1], bottom - h)]):
            after = k == 1
            box = (left, y0, right, y0 + h)
            if after:
                draw.rectangle(box, fill=(234, 240, 255), outline=COBALT, width=3)
            else:
                draw.rectangle(box, outline=(203, 213, 225), width=2)
            draw.text((left + 28, y0 + 22), tag, font=body, fill=COBALT if after else MUTED)
            f, ls = fit(_clean(text), "display" if after else "text", right - left - 120, 2, 60 if after else 54, 36)
            _lines(draw, ls, f, left + 28, y0 + (h - _block_height(f, len(ls))) / 2 + 14, INK if after else MUTED)
        _arrow_down(draw, left + 40, top + h + 12, bottom - h - 12)
    elif kind == "steps":
        n = len(items)
        h = (bottom - top) // n
        num = font("mono", 64)
        for i, text in enumerate(items):
            y0 = top + i * h
            if i:
                draw.line((left, y0, right, y0), fill=LINE, width=2)
            _, nt, _, nb = num.getbbox("1")
            draw.text((left, y0 + (h - (nb - nt)) / 2 - nt), str(i + 1), font=num, fill=COBALT)
            f, ls = fit(_clean(text), "text", right - left - 110, 2, 54 if n <= 3 else 46, 36)
            _lines(draw, ls, f, left + 110, y0 + (h - _block_height(f, len(ls))) / 2, INK)
    else:  # points
        n = len(items)
        h = (bottom - top) // n
        for i, text in enumerate(items):
            y0 = top + i * h
            if i:
                draw.line((left, y0, right, y0), fill=LINE, width=2)
            cy = y0 + h // 2
            draw.rectangle((left, cy - 10, left + 20, cy + 10), fill=COBALT)
            f, ls = fit(_clean(text), "text", right - left - 60, 2, 56, 36)
            _lines(draw, ls, f, left + 60, y0 + (h - _block_height(f, len(ls))) / 2, INK)
    return img
