"""장면 한 장(1080×1920 PNG)을 Pillow로 만든다.

이미지는 지금 숏폼 가로 배치와 같은 방식(docs/design/worker-mac-pipeline.md 5.1)으로 훅 띠와 자막 영역 사이에 통째로
넣고, 위아래는 같은 이미지를 화면 가득 키워 흐리게 깐다. 훅 띠·자막·안내 화면은 worker의 render.overlays가 그린 PNG를
그대로 덧씌운다. 정지 화면이라 장면마다 한 번만 그리면 되고, FFmpeg는 장면을 잇고 음악만 붙인다.
"""

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from devlog.sources import Commit
from render.compose import FG_BOTTOM, FG_TOP
from render.overlays import W, H, _clean, _fit, _font, end_card_png, hook_title_png, subtitle_png

FG_W, FG_H = W, FG_BOTTOM - FG_TOP  # 1080×820
BG_DARK = (30, 34, 44)  # 흐린 배경(60% 어둡게)보다 밝아 카드 영역이 보인다
YELLOW = (0xF2, 0xC1, 0x4E)
GREY = (150, 156, 168)
ACCOUNT = "@cutpick.devlog"  # 개발 일지 인스타그램 계정(사용자 결정, 2026-12-11)


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(img, size, Image.Resampling.LANCZOS)


def _contain(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.contain(img, size, Image.Resampling.LANCZOS)


def place(img: Image.Image) -> Image.Image:
    """이미지를 흐린 배경 위 가운데(훅 띠와 자막 영역 사이)에 통째로 둔다.

    우리가 만든 숏츠 화면(9:16, 1080×1920 또는 그 축소)은 그 숏츠의 훅 띠와 자막을 빼고 가운데 화면(1080×1920
    기준 y 460~1280)만 쓴다. 통째로 두면 작게 줄어 두 훅·자막이 겹쳐 보인다."""
    img = img.convert("RGB")
    w, h = img.size
    if w * H == h * W:
        img = img.crop((0, round(h * FG_TOP / H), w, round(h * FG_BOTTOM / H)))
    small = _cover(img, (W // 4, H // 4)).filter(ImageFilter.GaussianBlur(8))
    bg = small.resize((W, H), Image.Resampling.BILINEAR).point(lambda v: int(v * 0.6))
    fg = _contain(img, (FG_W, FG_H))
    y = min(max((H - fg.height) // 2, FG_TOP), FG_BOTTOM - fg.height)
    bg.paste(fg, ((W - fg.width) // 2, y))
    return bg


def _panel() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (FG_W, FG_H), BG_DARK)
    return img, ImageDraw.Draw(img)


# 글자 카드 바탕색: 장면 번호로 돌려 써서 카드가 이어져도 장면이 바뀐 것이 보인다
CARD_COLORS = [(28, 46, 84), (62, 36, 84), (20, 70, 72), (88, 44, 30), (40, 52, 64)]


def text_card(text: str, number: int) -> Image.Image:
    """짧은 제목을 크게. 왼쪽 위에 장면 번호(01, 02 …)."""
    top = CARD_COLORS[(number - 1) % len(CARD_COLORS)]
    img = Image.new("RGB", (FG_W, FG_H))
    draw = ImageDraw.Draw(img)
    for y in range(FG_H):  # 위에서 아래로 조금 어두워지는 바탕
        k = 1 - 0.45 * y / FG_H
        draw.line((0, y, FG_W, y), fill=tuple(int(c * k) for c in top))
    draw.text((70, 50), f"{number:02d}", font=_font(96), fill=YELLOW)
    font, lines = _fit(_clean(text), FG_W - 160, 2, 120, 72)
    line_h = round(font.size * 1.3)
    y0 = (FG_H - line_h * len(lines)) / 2 + 40
    for i, line in enumerate(lines):
        draw.text(((FG_W - font.getlength(line)) / 2, y0 + i * line_h), line, font=font, fill="white")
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
    """오늘 숫자: 커밋·바뀐 파일·테스트 파일."""
    img, draw = _panel()
    rows = [("작업 기록", len(commits)), ("바뀐 파일", sum(c.files for c in commits)),
            ("바뀐 테스트", sum(c.tests for c in commits))]
    title = _font(52)
    head = f"{day_number}일차 오늘의 숫자"
    draw.text(((FG_W - title.getlength(head)) / 2, 70), head, font=title, fill=GREY)
    label, number = _font(64), _font(120)
    for i, (name, value) in enumerate(rows):
        y = 200 + i * 190
        draw.text((140, y + 40), name, font=label, fill="white")
        v = f"{value}"
        draw.text((FG_W - 140 - number.getlength(v), y), v, font=number, fill=YELLOW)
    return img


_PREFIX = re.compile(r"^\w+(\([^)]*\))?!?:\s*")


def log_card(commits: list[Commit]) -> Image.Image:
    """커밋 제목 목록을 터미널 화면처럼. 많으면 마지막 몇 개와 남은 수."""
    img, draw = _panel()
    draw.rectangle((0, 0, FG_W, 70), fill=(36, 39, 48))
    for i, color in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
        draw.ellipse((40 + i * 50, 20, 70 + i * 50, 50), fill=color)
    font, small = _font(40), _font(34)
    show = commits[-8:]
    y = 100
    if len(commits) > len(show):
        draw.text((50, y), f"… 앞선 기록 {len(commits) - len(show)}개", font=small, fill=GREY)
        y += 60
    for c in show:
        subject = _clean(_PREFIX.sub("", c.subject))
        draw.text((50, y + 4), c.time, font=small, fill=(98, 197, 84))
        line = subject
        while line and font.getlength(line) > FG_W - 200:
            line = line[:-1]
        if line != subject:
            line = line.rstrip() + "…"
        draw.text((160, y), line, font=font, fill="white")
        y += 78
    return img


def _over(base: Image.Image, png: Path) -> Image.Image:
    with Image.open(png) as layer:
        out = base.convert("RGBA")
        out.alpha_composite(layer.convert("RGBA"))
        return out.convert("RGB")


def scene_still(picture: Image.Image, hook: str, subtitle: str, emphasis: list[str], work: Path, name: str) -> Path:
    """장면 한 장: 배치 + 훅 띠 + 자막."""
    img = _over(place(picture), hook_title_png(balance(hook), work / f"{name}-hook.png"))
    if subtitle:
        img = _over(img, subtitle_png(subtitle, emphasis, work / f"{name}-sub.png"))
    dest = work / f"{name}.png"
    img.save(dest)
    return dest


def end_still(last: Path, day_number: int, work: Path) -> Path:
    """마지막 안내 화면: 마지막 장면을 흐리고 어둡게 덮은 뒤 'CutPick 개발 일지 N일차'와 계정 이름.
    흐리지 않으면 아래 장면 글자가 비쳐 안내 문구와 겹쳐 읽힌다."""
    with Image.open(last) as base:
        img = _over(base.convert("RGB").filter(ImageFilter.GaussianBlur(24)), end_card_png(f"CutPick 개발 일지\n{day_number}일차", work / "end-card.png"))
    draw = ImageDraw.Draw(img)
    font = _font(56)
    draw.text(((W - font.getlength(ACCOUNT)) / 2, H / 2 + 150), ACCOUNT, font=font, fill=YELLOW)
    dest = work / "end.png"
    img.save(dest)
    return dest


def _gradient(number: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    top = CARD_COLORS[(number - 1) % len(CARD_COLORS)]
    img = Image.new("RGB", (FG_W, FG_H))
    draw = ImageDraw.Draw(img)
    for y in range(FG_H):
        k = 1 - 0.45 * y / FG_H
        draw.line((0, y, FG_W, y), fill=tuple(int(c * k) for c in top))
    return img, draw


def _box_text(draw: ImageDraw.ImageDraw, text: str, box: tuple[int, int, int, int], size: int, fill) -> None:
    """상자 안 가운데에 글자(두 줄까지, 넘치면 줄인다)."""
    x0, y0, x1, y1 = box
    font, lines = _fit(_clean(text), x1 - x0 - 60, 2, size, 36)
    line_h = round(font.size * 1.25)
    y = (y0 + y1 - line_h * len(lines)) / 2
    for line in lines:
        draw.text(((x0 + x1 - font.getlength(line)) / 2, y), line, font=font, fill=fill)
        y += line_h


def _arrow_down(draw: ImageDraw.ImageDraw, cx: int, y0: int, y1: int) -> None:
    draw.line((cx, y0, cx, y1 - 18), fill=YELLOW, width=8)
    draw.polygon([(cx - 26, y1 - 26), (cx + 26, y1 - 26), (cx, y1)], fill=YELLOW)


def explain_card(kind: str, title: str, items: list[str], number: int) -> Image.Image:
    """그날 변화를 그림으로: before_after(위 전·아래 후), steps(번호 상자 흐름), points(체크 목록)."""
    img, draw = _gradient(number)
    draw.text((60, 40), f"{number:02d}", font=_font(64), fill=YELLOW)
    head, lines = _fit(_clean(title), FG_W - 260, 1, 64, 40)
    draw.text(((FG_W - head.getlength(lines[0])) / 2, 48), lines[0], font=head, fill="white")
    top, bottom, left, right = 160, FG_H - 40, 70, FG_W - 70
    if kind == "before_after":
        h = (bottom - top - 90) // 2
        before, after = (left, top, right, top + h), (left, bottom - h, right, bottom)
        draw.rounded_rectangle(before, radius=28, fill=None, outline=GREY, width=4)
        draw.rounded_rectangle(after, radius=28, fill=(255, 250, 235), outline=YELLOW, width=6)
        tag = _font(36)
        draw.text((left + 24, top + 16), "전", font=tag, fill=GREY)
        draw.text((left + 24, bottom - h + 16), "후", font=tag, fill=(150, 110, 20))
        _box_text(draw, items[0], before, 58, (210, 214, 222))
        _box_text(draw, items[1], after, 62, (30, 34, 44))
        _arrow_down(draw, FG_W // 2, top + h + 10, bottom - h - 10)
    elif kind == "steps":
        n = len(items)
        gap = 46
        h = (bottom - top - gap * (n - 1)) // n
        for i, text in enumerate(items):
            y0 = top + i * (h + gap)
            box = (left + 110, y0, right, y0 + h)
            draw.rounded_rectangle(box, radius=24, fill=(255, 255, 255))
            r = min(44, h // 2 - 6)
            cy = y0 + h // 2
            draw.ellipse((left + 10, cy - r, left + 10 + 2 * r, cy + r), fill=YELLOW)
            num = _font(round(r * 1.1))
            draw.text((left + 10 + r - num.getlength(str(i + 1)) / 2, cy - r * 0.62), str(i + 1), font=num, fill=(30, 34, 44))
            _box_text(draw, text, box, 54 if n <= 3 else 46, (30, 34, 44))
            if i < n - 1:
                _arrow_down(draw, left + 10 + r, y0 + h + 4, y0 + h + gap - 4)
    else:  # points
        n = len(items)
        h = (bottom - top) // n
        for i, text in enumerate(items):
            cy = top + i * h + h // 2
            draw.ellipse((left, cy - 40, left + 80, cy + 40), fill=YELLOW)
            draw.line((left + 20, cy, left + 36, cy + 18, left + 62, cy - 18), fill=(30, 34, 44), width=10, joint="curve")
            font, lines = _fit(_clean(text), right - left - 120, 2, 64, 40)
            line_h = round(font.size * 1.25)
            y = cy - line_h * len(lines) / 2
            for line in lines:
                draw.text((left + 120, y), line, font=font, fill="white")
                y += line_h
    return img
