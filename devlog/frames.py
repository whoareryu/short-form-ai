"""장면 한 장(1080×1920 PNG)을 Pillow로 만든다.

화면은 서비스와 같은 밝은 바탕(#F8FAFC)이다. 위에 훅(잉크 글자, 왼쪽 정렬), 가운데 무대(y 460~960)에 화면 캡처·카드,
무대 아래 자막 띠(y 980~1120, 인스타 릴스 자막 배치 가이드 render.safezone, 사용자 결정 2026-12-27)에 자막(잉크 글자,
강조 낱말은 강조색)을 둔다. 화면 캡처는 어두운 미리보기 바탕(#0B0F17) 위에 통째로 넣고
(docs/design/worker-mac-pipeline.md 5.1과 같은 자리), 같은 이미지를 흐려 깔지 않는다. 카드 무대는 잉크·강조색·밝은
바탕을 장면마다 바꿔 장면이 바뀐 것이 보이게 한다. 글꼴과 색은 worker의 render.reelstyle을 쓴다.
정지 화면이라 장면마다 한 번만 그리면 되고, FFmpeg는 장면을 잇고 음악만 붙인다.
"""

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from devlog.sources import Commit
from render.compose import FG_BOTTOM, FG_TOP
from render.overlays import W, H, _clean, _font, _wrap
from render.reelstyle import (BRAND, COBALT, COBALT_HI, DECK, INK, LINE, MARGIN, MUTED, PAPER, RIGHT_SAFE, SOFT, TAPE_PAD,
                              WHITE, block_height, end_card_png, fit, font, sentence_end, tape_block)
from render.safezone import CAPTION_BAND, CAPTION_H, SAFE_BOTTOM

STAGE_BOTTOM = CAPTION_BAND[0] - 20  # 무대 아랫변(무대 460~960, 그 아래 자막 띠 980~1120)
FG_W, FG_H = W, STAGE_BOTTOM - FG_TOP  # 1080×500
YELLOW = BRAND  # 배지 글자 색(studio.variants와 같다)
ACCOUNT = "@cutpick.ai"  # 개발 일지 인스타그램 계정(사용자 결정 2026-12-11, 2026-12-18 @cutpick.devlog에서 이름 바꿈)
DARK_LINE = (51, 65, 85)  # 어두운 무대 위 가는 선
HOOK_TOP = 248  # 첫 장면 훅 첫 테이프 윗변(인스타 위 UI 아래, 두 줄이면 무대 바로 위에서 끝난다)
SHOT_W = 760  # 세로 화면 캡처는 이 폭으로 키워 위쪽부터 보여 준다(작은 UI 글자가 읽히게)
FOOT_TOP = SAFE_BOTTOM  # 바닥 띠(어두운 바탕) 윗변 1600. 아래 비우기(render.safezone)라 글자는 두지 않는다
ACCOUNT_Y = SAFE_BOTTOM - 40  # 계정 줄(26px) 윗변: 자막 아래 밝은 바탕, 안전 영역 안
SUB_SIZE, SUB_MIN = 56, 48  # 자막 글자 크기(두 줄이 안 들어가면 SUB_MIN까지 줄인다). 56px 두 줄(줄 간격 1.4)이 137로 자막 띠(140)에 든다
SUB_LEADING = 1.4
SUB_W = W - MARGIN - RIGHT_SAFE  # 자막 폭
LINE_CHARS = 18  # SUB_MIN 글자로 자막 한 줄에 드는 한글 수(758px, 대본 프롬프트에 알려 준다)


def _contain(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.contain(img, size, Image.Resampling.LANCZOS)


def place(img: Image.Image) -> Image.Image:
    """밝은 바탕 가운데 무대(y 460~960, 위 훅 자리와 아래 자막 띠 사이)에 이미지를 어두운 미리보기 바탕과 함께 통째로 둔다.

    우리가 만든 숏츠 화면(9:16, 1080×1920 또는 그 축소)은 그 숏츠의 훅 띠와 자막을 빼고 가운데 화면(1080×1920
    기준 y 460~1280)만 쓴다. 통째로 두면 작게 줄어 두 훅·자막이 겹쳐 보인다."""
    img = img.convert("RGB")
    w, h = img.size
    bg = Image.new("RGB", (W, H), PAPER)
    if w * H == h * W:  # 우리 숏츠: 가운데 화면만 잘라 무대를 채운다(양옆이 조금 잘린다)
        img = img.crop((0, round(h * FG_TOP / H), w, round(h * FG_BOTTOM / H)))
        bg.paste(ImageOps.fit(img, (FG_W, FG_H), Image.Resampling.LANCZOS), (0, FG_TOP))
        return bg
    bg.paste(DECK, (0, FG_TOP, FG_W, STAGE_BOTTOM))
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
    f, lines = fit(_clean(text), "display", FG_W - 2 * MARGIN, 3, 104, 64)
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
    _lines(draw, [f"{day_number}일차 오늘의 숫자"], font("text", 40), MARGIN, 40, SOFT)
    label, number = font("text", 52), font("mono", 96)
    top = 112
    row_h = (FG_H - top - 24) // len(rows)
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
    """커밋 제목 목록을 작업 기록 화면처럼(어두운 미리보기 바탕, 시각은 고정폭). 많으면 마지막 몇 개와 남은 수.
    행 높이는 무대 높이를 나눠 쓰고, 행이 넉넉하면 긴 제목을 두 줄로 보여 준다."""
    img, draw = _stage(DECK)
    mono, small = font("mono", 38), font("text", 36)
    draw.text((MARGIN, 32), "$ git log --today", font=font("mono", 34), fill=(148, 163, 184))
    show = commits[-5:]
    y = 96
    if len(commits) > len(show):
        draw.text((MARGIN, y), f"앞선 기록 {len(commits) - len(show)}개", font=small, fill=MUTED)
        y += 56
    row_h = (FG_H - y - 24) // max(len(show), 4)
    room = FG_W - MARGIN - (MARGIN + 160)
    for c in show:
        draw.line((MARGIN, y, FG_W - MARGIN, y), fill=(30, 41, 59), width=2)
        f, lines = fit(_clean(_PREFIX.sub("", c.subject)), "text", room, 2 if row_h >= 130 else 1, 42, 36)
        if len(lines) == 1 and f.getlength(lines[0]) > room:  # 한 줄에 다 안 들어가면 말줄임
            line = lines[0]
            while line and f.getlength(line + "…") > room:
                line = line[:-1]
            lines = [line.rstrip() + "…"]
        block = _block_height(f, len(lines), 1.3)
        top = y + (row_h - block) / 2
        _, mt, _, mb = mono.getbbox("0")
        _, ft, _, fb = f.getbbox("한")
        draw.text((MARGIN, top + (fb - ft - (mb - mt)) / 2 - mt), c.time, font=mono, fill=COBALT_HI)
        _lines(draw, lines, f, MARGIN + 160, top, WHITE, 1.3)
        y += row_h
    return img


def _hook(img: Image.Image, hook: str) -> None:
    """첫 장면 훅: 강조색 짧은 선 + 잉크 테이프에 밝은 큰 글자, 왼쪽 정렬, 두 줄까지(사진 홍보 영상 훅과 같은 모양). 무대 바로 위."""
    f, lines = fit(sentence_end(_clean(hook)), "display", W - MARGIN - RIGHT_SAFE - 2 * TAPE_PAD[0], 2, 80, 56)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rectangle((MARGIN - TAPE_PAD[0], HOOK_TOP - 18, MARGIN - TAPE_PAD[0] + 63, HOOK_TOP - 13), fill=COBALT)  # 홍보 훅과 같은 짧은 선
    tape_block(draw, lines, f, MARGIN - TAPE_PAD[0], HOOK_TOP + block_height(f, len(lines)) / 2, INK + (255,),
               lambda line: [(line, PAPER)])
    img.paste(layer, (0, 0), layer)


def _running_head(draw: ImageDraw.ImageDraw, hook: str) -> None:
    """둘째 장면부터: 같은 훅을 작은 머리 줄로(중간부터 본 사람도 주제를 안다). 무대 위 왼쪽, 잉크 글자."""
    f, lines = fit(sentence_end(_clean(hook)), "text", W - MARGIN - RIGHT_SAFE, 2, 46, 40)
    _lines(draw, lines, f, MARGIN, FG_TOP - 34 - _block_height(f, len(lines), 1.3), INK, 1.3)


def _subtitle(draw: ImageDraw.ImageDraw, text: str, emphasis: list[str]) -> None:
    """자막: 무대 아래 자막 띠(980~1120) 가운데, 잉크 글자 왼쪽 정렬, 강조 낱말은 강조색(밝은 바탕이라 노랑 대신)."""
    from render.reelstyle import _emphasis

    clean = sentence_end(_clean(text))
    f, lines = fit(clean, "text", SUB_W, 2, SUB_SIZE, SUB_MIN)
    _, top, _, bottom = f.getbbox("한Ag")
    colorize = _emphasis(clean, emphasis, INK, COBALT)
    y = CAPTION_BAND[0] + (CAPTION_H - _block_height(f, len(lines), SUB_LEADING)) / 2  # 자막 띠 가운데
    for line in lines:
        x = MARGIN
        for part, color in colorize(line):
            draw.text((x, y - top), part, font=f, fill=color)
            x += f.getlength(part)
        y += round((bottom - top) * SUB_LEADING)


def subtitle_fits(text: str) -> bool:
    """자막이 가장 작은 크기(SUB_MIN)로 두 줄 안에 드는가(넘치면 fit이 뒷줄을 버린다)."""
    return len(_wrap(sentence_end(_clean(text)), font("text", SUB_MIN), SUB_W)) <= 2


def _foot(draw: ImageDraw.ImageDraw) -> None:
    """바닥 띠(어두운 미리보기 색, 글자 없음)와 그 위 밝은 바탕의 작은 계정 이름(안전 영역 안). 화면 아래까지 구도를 닫는다."""
    draw.rectangle((0, FOOT_TOP, W, H), fill=DECK)
    draw.text((MARGIN, ACCOUNT_Y), f"CutPick 개발 일지  {ACCOUNT}", font=font("text", 26), fill=MUTED)


def scene_still(picture: Image.Image, hook: str, subtitle: str, emphasis: list[str], work: Path, name: str,
                lead: bool = False) -> Path:
    """장면 한 장: 밝은 바탕 + 가운데 무대 + 훅 + 자막. lead(첫 장면)면 큰 훅 테이프, 아니면 작은 머리 줄."""
    img = place(picture)
    _foot(ImageDraw.Draw(img))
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


def explain_card(kind: str, title: str, items: list[str], number: int) -> Image.Image:
    """그날 변화를 그림으로: before_after(옅은 '이전' 판 위에 잉크 '이제' 판이 겹침), steps(번호 목록), points(표시 목록).
    밝은 바탕 무대(위아래 가는 선), 제목과 글은 왼쪽 정렬."""
    img, draw = _stage(PAPER)
    draw.line((0, 1, FG_W, 1), fill=LINE, width=2)
    draw.line((0, FG_H - 2, FG_W, FG_H - 2), fill=LINE, width=2)
    head, lines = fit(_clean(title), "display", FG_W - 2 * MARGIN, 1, 56, 40)
    _lines(draw, lines, head, MARGIN, 32, INK)
    top, bottom, left, right = 112, FG_H - 28, MARGIN, FG_W - MARGIN
    if kind == "before_after":  # 전은 옅은 판에 흐린 글자로 작게, 후는 잉크 판에 굵은 흰 글자로 크게 전 판을 조금 덮는다
        label = font("text", 30)
        split = top + (bottom - top) * 2 // 5
        before = (left, top, right - 72, split + 40)
        draw.rectangle(before, fill=(241, 245, 249))
        draw.text((before[0] + 32, before[1] + 24), "이전", font=label, fill=MUTED)
        f, ls = fit(_clean(items[0]), "text", before[2] - before[0] - 64, 2, 44, 34)
        _lines(draw, ls, f, before[0] + 32, top + 64 + (split - top - 64 - _block_height(f, len(ls))) / 2, MUTED)
        after = (left + 72, split, right, bottom)
        draw.rectangle(after, fill=INK)
        draw.rectangle((after[0], after[1], after[0] + 9, after[3]), fill=COBALT)
        draw.text((after[0] + 48, after[1] + 20), "이제", font=label, fill=COBALT_HI)
        f, ls = fit(_clean(items[1]), "display", after[2] - after[0] - 96, 2, 60, 40)
        _lines(draw, ls, f, after[0] + 48, after[1] + (after[3] - after[1] - _block_height(f, len(ls))) / 2 + 20, WHITE)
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
            f, ls = fit(_clean(text), "text", right - left - 120, 2 if h >= 110 else 1, 48 if n <= 3 else 40, 34)
            _lines(draw, ls, f, left + 120, y0 + (h - _block_height(f, len(ls))) / 2, INK)
    else:  # points
        n = len(items)
        h = (bottom - top) // n
        for i, text in enumerate(items):
            y0 = top + i * h
            if i:
                draw.line((left, y0, right, y0), fill=LINE, width=2)
            cy = y0 + h // 2
            draw.rectangle((left, cy - 12, left + 24, cy + 12), fill=COBALT)
            f, ls = fit(_clean(text), "text", right - left - 64, 2 if h >= 110 else 1, 48 if n <= 3 else 40, 34)
            _lines(draw, ls, f, left + 64, y0 + (h - _block_height(f, len(ls))) / 2, INK)
    return img
