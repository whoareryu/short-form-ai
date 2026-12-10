"""훅 제목·자막·안내 화면을 1080×1920 투명 PNG로 그린다(docs/design/worker-mac-pipeline.md 5.1).

FFmpeg에 글자 그리기 기능이 없어 Pillow로 그리고 overlay로 덧씌운다. 글꼴(Pretendard)에 없는 글자(이모지 등)는
빈 상자로 그리지 않고 뺀다.
"""

import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from plan.subtitles import has_word

W, H = 1080, 1920
FONT = Path(__file__).resolve().parent.parent / "assets/fonts/Pretendard-ExtraBold.otf"
WHITE, BLACK, YELLOW = (255, 255, 255, 255), (0, 0, 0, 255), (0xF2, 0xC1, 0x4E, 255)

HOOK_BAND = (160, 460)  # 위쪽 반투명 띠의 세로 범위
SUB_TOP = H * 2 // 3  # 자막은 아래쪽 1/3 안에만
SUB_CENTER = 1460  # 자막 덩어리의 세로 가운데(화면 맨 아래 앱 버튼을 피한다)
CAPTION_TOP_CENTER = sum(HOOK_BAND) // 2  # 홍보 영상 위쪽 문구의 세로 가운데: 훅 띠 자리(훅은 첫 1.5초뿐, 첫 장면 문구는 늘 아래). 사진 자리(460~)를 가리지 않는다
SUB_STROKE = 10
SUB_SHADOW = (6, 10, 0.6)  # 자막 그림자: 아래로 6px, 흐림 반경 10, 진하기 60%


@lru_cache(maxsize=32)
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size, layout_engine=ImageFont.Layout.BASIC)


def _mask(ch: str) -> tuple:
    m = _font(40).getmask(ch)
    return m.size, bytes(m)


@lru_cache(maxsize=4096)
def _has_glyph(ch: str) -> bool:
    return _mask(ch) != _mask("￿")  # U+FFFF는 어느 글꼴에도 없어 빈 상자(.notdef)가 나온다


def _clean(text: str) -> str:
    """글꼴에 없는 글자와 제어 문자를 빼고 줄마다 띄어쓰기를 하나로 줄인다. 빈 줄은 뺀다."""
    kept = "".join(ch for ch in text
                   if ch == "\n" or (not unicodedata.category(ch).startswith("C") and _has_glyph(ch)))
    return "\n".join(line for line in (" ".join(raw.split()) for raw in kept.split("\n")) if line)


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """낱말 단위로 줄을 바꾸고, 한 줄보다 긴 낱말은 글자 단위로 자른다. "\n"은 그대로 줄바꿈이다."""
    fits = lambda s: font.getlength(s) <= max_w  # noqa: E731
    lines = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            cand = f"{cur} {word}" if cur else word
            if fits(cand):
                cur = cand
                continue
            if cur:
                lines.append(cur)
            cur = word
            while not fits(cur):
                n = 1
                while fits(cur[:n + 1]):
                    n += 1
                lines.append(cur[:n])
                cur = cur[n:]
        if cur:
            lines.append(cur)
    return lines


def _fit(text: str, max_w: int, max_lines: int, size: int, min_size: int) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """max_lines 줄 안에 들어갈 때까지 글자 크기를 줄인다. 가장 작은 크기로도 넘치면 뒷줄을 버린다."""
    while True:
        font = _font(size)
        lines = _wrap(text, font, max_w)
        if len(lines) <= max_lines or size <= min_size:
            return font, lines[:max_lines]
        size = max(min_size, size - 4)


def _canvas() -> Image.Image:
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def _draw_block(draw: ImageDraw.ImageDraw, lines: list[str], font: ImageFont.FreeTypeFont, center_y: float,
                colorize=lambda line: [(line, WHITE)], stroke: int = 0) -> None:
    """줄들을 가로 가운데, 세로 center_y에 맞춰 그린다. 테두리를 먼저 다 그리고 글자를 덮어 그린다."""
    line_h = round(font.size * 1.25)
    ascent, descent = font.getmetrics()
    y0 = center_y - line_h * len(lines) / 2 + (line_h - ascent - descent) / 2
    for i, line in enumerate(lines):
        x0, y = (W - font.getlength(line)) / 2, y0 + i * line_h
        if stroke:
            draw.text((x0, y), line, font=font, fill=BLACK, stroke_width=stroke, stroke_fill=BLACK)
        x = x0
        for part, color in colorize(line):
            draw.text((x, y), part, font=font, fill=color)
            x += font.getlength(part)


def hook_title_png(text: str, dest: Path) -> Path:
    """위쪽 반투명 띠에 흰 글씨 최대 2줄. 넘치면 글자 크기를 줄인다."""
    img = _canvas()
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, HOOK_BAND[0], W - 1, HOOK_BAND[1] - 1), fill=(0, 0, 0, 160))
    font, lines = _fit(_clean(text), W - 2 * 60, 2, 88, 48)
    _draw_block(draw, lines, font, sum(HOOK_BAND) / 2)
    img.save(dest)
    return dest


def subtitle_png(text: str, emphasis_words: list[str], dest: Path, center_y: int = SUB_CENTER) -> Path:
    """아래쪽 1/3(center_y를 주면 그 높이)에 검은 테두리와 흐린 그림자를 깐 흰 글씨.
    강조 단어(낱말 앞부분이 같은 것, plan과 같은 규칙)는 노란색."""
    text = _clean(text)
    parts = sorted({p for w in emphasis_words if has_word(text, w) for p in w.split()}, key=len, reverse=True)

    def colorize(line: str) -> list[tuple[str, tuple]]:
        out = []
        for i, word in enumerate(line.split(" ")):
            sep = " " if i else ""
            hit = next((p for p in parts if word.startswith(p)), "")
            out += [(sep, WHITE), (hit, YELLOW), (word[len(hit):], WHITE)]
        return [(s, c) for s, c in out if s]

    font, lines = _fit(text, W - 2 * 60, 2, 80, 48)
    text_layer = _canvas()
    _draw_block(ImageDraw.Draw(text_layer), lines, font, center_y, colorize, stroke=SUB_STROKE)
    # 흐린 배경·밝은 화면에서도 읽히게 글자 모양을 아래로 밀어 흐린 반투명 그림자를 깐다
    dy, blur, strength = SUB_SHADOW
    silhouette = Image.new("L", (W, H), 0)
    silhouette.paste(text_layer.getchannel("A"), (0, dy))
    shadow_alpha = silhouette.filter(ImageFilter.GaussianBlur(blur)).point(lambda a: round(a * strength))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.putalpha(shadow_alpha)
    img.alpha_composite(text_layer)
    img.save(dest)
    return dest


def end_card_png(text: str, dest: Path) -> Path:
    """화면 전체를 어둡게 덮고 가운데에 안내 문구. 긴 링크는 글자 단위로 줄을 바꾼다."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 190))
    font, lines = _fit(_clean(text), W - 2 * 80, 5, 80, 40)
    _draw_block(ImageDraw.Draw(img), lines, font, H / 2)
    img.save(dest)
    return dest


AI_BADGE_TOP = 660  # "AI 음성" 표시 윗변: 훅 띠(160~460, 위쪽 문구도 이 안) 아래, 인스타 상단 UI 밖
AI_BADGE_RIGHT = 40


def ai_voice_badge_png(dest: Path) -> Path:
    """오른쪽 위 작은 "AI 음성" 글자, 반투명 어두운 둥근 바탕."""
    img = _canvas()
    draw = ImageDraw.Draw(img)
    font = _font(34)
    text = "AI 음성"
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    pad_x, pad_y = 22, 12
    box_w, box_h = right - left + 2 * pad_x, bottom - top + 2 * pad_y
    x0, y0 = W - AI_BADGE_RIGHT - box_w, AI_BADGE_TOP
    draw.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=box_h // 2, fill=(0, 0, 0, 150))
    draw.text((x0 + pad_x - left, y0 + pad_y - top), text, font=font, fill=WHITE)
    img.save(dest)
    return dest
