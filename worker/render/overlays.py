"""훅 제목·자막·안내 화면·스티커를 1080×1920 투명 PNG로 그린다(docs/design/worker-mac-pipeline.md 5.1).

글자·띠·스티커는 인스타 릴스 자막 배치 가이드(render.safezone, 사용자 결정 2026-12-27)의 안전 영역 x 152~928·y 210~1600
안에 두고, 자막은 자막 띠(위에서 980~1120px) 가운데에 한 줄로 그린다.

FFmpeg에 글자 그리기 기능이 없어 Pillow로 그리고 overlay로 덧씌운다. 글꼴(Pretendard)에 없는 글자(이모지 등)는
빈 상자로 그리지 않고 뺀다.
"""

import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from plan.subtitles import has_word
from render.safezone import CAPTION_CENTER, SAFE, SAFE_LEFT, SAFE_RIGHT, SAFE_TOP, SAFE_W

W, H = 1080, 1920
FONT = Path(__file__).resolve().parent.parent / "assets/fonts/Pretendard-ExtraBold.otf"
WHITE, BLACK, YELLOW = (255, 255, 255, 255), (0, 0, 0, 255), (0xF2, 0xC1, 0x4E, 255)

HOOK_BAND = (160, 460)  # 훅 자리의 세로 범위(홍보 사진·개발 일지 무대 위 끝 FG_TOP·홍보 훅 자리). 숏폼 훅 띠는 SAFE_TOP 아래부터 같은 두께
HOOK_BOTTOM = SAFE_TOP + HOOK_BAND[1] - HOOK_BAND[0]  # 숏폼 훅 띠(기본 자리 210~510) 아래 끝. 가로 원본 위 끝(compose.SHORT_FG_TOP)
SUB_TOP = H * 2 // 3  # 가로 원본 아래 끝(render.compose.FG_BOTTOM)·홍보 훅 자리 아래 끝. 예전 자막 영역(아래 1/3) 위 끝
SUB_CENTER = round(CAPTION_CENTER)  # 자막 덩어리의 세로 가운데(1050, 자막 띠 980~1120. 2026-12-27 전에는 1460)
SUB_STROKE = 10
SUB_SHADOW = (6, 10, 0.6)  # 자막 그림자: 아래로 6px, 흐림 반경 10, 진하기 60%
SUB_MAX_W = SAFE_W - 2 * SUB_STROKE  # 자막 한 줄 최대 폭(756, 테두리까지 안전 영역 x 152~928 안. 전에는 960)
SUB_TWO_LINE = 54  # 한 줄에 안 드는 자막(사용자가 길게 고친 글)만 두 줄로: 줄 높이 68 × 2와 테두리가 자막 띠 높이 140에 든다
HOOK_PAD = 24  # 훅 띠 안 글자 좌우 여백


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
                colorize=lambda line: [(line, WHITE)], stroke: int = 0) -> list[tuple[float, float]]:
    """줄들을 가로 가운데, 세로 center_y에 맞춰 그린다. 테두리를 먼저 다 그리고 글자를 덮어 그린다.
    줄마다 그린 자리(x, y)를 돌려준다."""
    line_h = round(font.size * 1.25)
    ascent, descent = font.getmetrics()
    y0 = center_y - line_h * len(lines) / 2 + (line_h - ascent - descent) / 2
    origins = []
    for i, line in enumerate(lines):
        x0, y = (W - font.getlength(line)) / 2, y0 + i * line_h
        origins.append((x0, y))
        if stroke:
            draw.text((x0, y), line, font=font, fill=BLACK, stroke_width=stroke, stroke_fill=BLACK)
        x = x0
        for part, color in colorize(line):
            draw.text((x, y), part, font=font, fill=color)
            x += font.getlength(part)
    return origins


def hook_title_png(text: str, dest: Path, top: int = HOOK_BAND[0]) -> Path:
    """반투명 띠(기본 위쪽 HOOK_BAND, top을 주면 그 높이부터 같은 두께)에 흰 글씨 최대 2줄. 넘치면 글자 크기를 줄인다.
    띠는 안전 영역 안(가로 152~928, 윗변은 SAFE_TOP 아래)에만 그린다."""
    img = _canvas()
    draw = ImageDraw.Draw(img)
    top = max(top, SAFE_TOP)
    bottom = top + HOOK_BAND[1] - HOOK_BAND[0]
    draw.rectangle((SAFE_LEFT, top, SAFE_RIGHT - 1, bottom - 1), fill=(0, 0, 0, 160))
    font, lines = _fit(_clean(text), SAFE_W - 2 * HOOK_PAD, 2, 88, 48)
    _draw_block(draw, lines, font, (top + bottom) / 2)
    img.save(dest)
    return dest


def _subtitle_layer(text: str, emphasis_words: list[str], center_y: int, size: int):
    """검은 테두리와 흐린 그림자를 깐 흰 자막(강조 단어는 노란색). (그림, 글꼴, 줄, 줄마다 그린 자리)."""
    parts = sorted({p for w in emphasis_words if has_word(text, w) for p in w.split()}, key=len, reverse=True)

    def colorize(line: str) -> list[tuple[str, tuple]]:
        out = []
        for i, word in enumerate(line.split(" ")):
            sep = " " if i else ""
            hit = next((p for p in parts if word.startswith(p)), "")
            out += [(sep, WHITE), (hit, YELLOW), (word[len(hit):], WHITE)]
        return [(s, c) for s, c in out if s]

    font = _font(size)
    lines = _wrap(text, font, SUB_MAX_W)
    if len(lines) > 1:  # plan은 한 줄 조각을 만든다. 사용자가 길게 고친 자막만 두 줄로 줄여 자막 띠에 넣는다
        font, lines = _fit(text, SUB_MAX_W, 2, min(size, SUB_TWO_LINE), 40)
    text_layer = _canvas()
    origins = _draw_block(ImageDraw.Draw(text_layer), lines, font, center_y, colorize, stroke=SUB_STROKE)
    # 흐린 배경·밝은 화면에서도 읽히게 글자 모양을 아래로 밀어 흐린 반투명 그림자를 깐다
    dy, blur, strength = SUB_SHADOW
    silhouette = Image.new("L", (W, H), 0)
    silhouette.paste(text_layer.getchannel("A"), (0, dy))
    shadow_alpha = silhouette.filter(ImageFilter.GaussianBlur(blur)).point(lambda a: round(a * strength))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.putalpha(shadow_alpha)
    img.alpha_composite(text_layer)
    return img, font, lines, origins


def subtitle_png(text: str, emphasis_words: list[str], dest: Path, center_y: int = SUB_CENTER) -> Path:
    """자막 띠 가운데(center_y를 주면 그 높이)에 검은 테두리와 흐린 그림자를 깐 흰 글씨.
    강조 단어(낱말 앞부분이 같은 것, plan과 같은 규칙)는 노란색."""
    _subtitle_layer(_clean(text), emphasis_words, center_y, 80)[0].save(dest)
    return dest


HIGHLIGHT_SIZE = 92  # 하이라이트 자막 시작 글자 크기(풀자막 80)
HIGHLIGHT_PAD = (16, 14)  # 말하는 낱말 노란 바탕이 글자 밖으로 나가는 폭(가로, 세로). 가로는 테두리(10)를 덮는다


def subtitle_fits(line: str) -> bool:
    """자막 한 줄이 줄어들거나 접히지 않고 화면 한 줄에 들어가는가. 두 자막 모양 중 큰 하이라이트 크기로 잰다.

    plan이 자막 조각을 나눌 때 쓴다(글자 수만 세면 한글처럼 넓은 글자가 화면에서 두 줄로 접힌다)."""
    return _font(HIGHLIGHT_SIZE).getlength(_clean(line)) <= SUB_MAX_W


def highlight_pngs(text: str, emphasis_words: list[str], word_times: list, start: float, end: float,
                   dest: Path) -> list[tuple[Path, float, float]]:
    """하이라이트 자막: 말하는 낱말마다 한 장(노란 둥근 바탕 위 검은 글씨, 나머지는 풀자막 모양).

    word_times는 text.split() 낱말마다 [시작, 끝]. 장마다 그 낱말 시작부터 다음 낱말 시작까지 보여 빈틈을 앞 장으로
    메우고, 첫 장은 조각 start부터, 끝 장은 조각 end까지다. 글꼴에 없는 글자만 있는 낱말은 장을 만들지 않는다.
    바탕 그림(테두리·그림자)은 한 번만 그리고 낱말마다 바탕 표시만 더한다. 파일은 dest-0.png, dest-1.png …
    """
    words = [_clean(w) for w in text.split()]
    kept = [(k, t[0]) for k, (w, t) in enumerate(zip(words, word_times, strict=True)) if w]
    if not kept:
        return []
    clean = _clean(text)
    base, font, lines, origins = _subtitle_layer(clean, emphasis_words, SUB_CENTER, HIGHLIGHT_SIZE)
    owner = [k for k, w in enumerate(words) for ch in w if ch != " "]  # 띄어쓰기를 뺀 글자마다 낱말 번호
    # 낱말 번호 -> 줄마다 [(줄 번호, 글자 시작, 글자 끝)]. 긴 낱말은 줄을 넘어 갈라질 수 있다
    spans: dict[int, list[tuple[int, int, int]]] = {}
    n = 0
    for li, line in enumerate(lines):
        for ci, ch in enumerate(line):
            if ch == " ":
                continue
            k = owner[n]
            n += 1
            runs = spans.setdefault(k, [])
            if runs and runs[-1][0] == li and runs[-1][2] == ci:
                runs[-1] = (li, runs[-1][1], ci + 1)
            else:
                runs.append((li, ci, ci + 1))
    pad_x, pad_y = HIGHLIGHT_PAD
    out = []
    for j, (k, t0) in enumerate(kept):
        a = start if j == 0 else max(start, t0)
        b = end if j + 1 == len(kept) else min(end, kept[j + 1][1])
        if b <= a or k not in spans:  # 앞 낱말과 같은 때 시작하거나 _fit이 버린 줄의 낱말
            continue
        img = base.copy()
        draw = ImageDraw.Draw(img)
        for li, c0, c1 in spans[k]:
            x0, y = origins[li]
            x = x0 + font.getlength(lines[li][:c0])
            part = lines[li][c0:c1]
            _, top, _, bottom = draw.textbbox((x0, y), lines[li], font=font)  # 줄의 글자 높이(낱말마다 같은 높이)
            box = (x - pad_x, top - pad_y, x + font.getlength(part) + pad_x, bottom + pad_y)
            draw.rounded_rectangle(box, radius=(box[3] - box[1]) // 4, fill=YELLOW)
            draw.text((x, y), part, font=font, fill=BLACK)
        png = dest.with_name(f"{dest.name}-{j}.png")
        img.save(png)
        out.append((png, a, b))
    return out


# 스티커 태그 8개와 그림(Fluent Emoji 3D PNG, MIT, worker/scripts/fetch_stickers.sh, docs/design/worker-style-assets.md 4장)
STICKER_TAGS = ("laugh", "clap", "heart", "fire", "surprise", "idea", "thumbs_up", "question")
STICKER_DIR = Path(__file__).resolve().parent.parent / "assets/stickers"
STICKER_SIZE = 256  # scale 1일 때 그림 한 변(px, 받은 그림 크기)


def sticker_png(tag: str, x: float, y: float, scale: float, dest: Path) -> Path:
    """투명 캔버스의 (x, y) 화면 비율 자리를 가운데로 스티커 그림(한 변 STICKER_SIZE*scale px)을 붙인다.
    그림이 안전 영역 밖으로 나가면 안으로 밀어 넣는다(인스타 버튼 줄·아래 설명 글 자리에 걸치지 않게).

    모르는 태그는 ValueError, 그림 파일이 없으면 FileNotFoundError(fetch_stickers.sh를 안 돌린 경우)."""
    if tag not in STICKER_TAGS:
        raise ValueError(f"모르는 스티커 태그: {tag}")
    src = STICKER_DIR / f"{tag}.png"
    if not src.is_file():
        raise FileNotFoundError(f"스티커 그림이 없다(worker/scripts/fetch_stickers.sh): {src}")
    side = min(max(1, round(STICKER_SIZE * scale)), SAFE_W)
    art = Image.open(src).convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)
    img = _canvas()
    left = min(max(round(x * W - side / 2), SAFE[0]), SAFE[2] - side)
    top = min(max(round(y * H - side / 2), SAFE[1]), SAFE[3] - side)
    img.paste(art, (left, top))  # 빈 캔버스라 알파를 그대로 옮긴다
    img.save(dest)
    return dest


def end_card_png(text: str, dest: Path) -> Path:
    """화면 전체를 어둡게 덮고 가운데에 안내 문구. 긴 링크는 글자 단위로 줄을 바꾼다."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 190))
    font, lines = _fit(_clean(text), SAFE_W - 40, 5, 80, 40)  # 글자는 안전 영역 안(가운데 정렬, 다섯 줄도 210~1600 안)
    _draw_block(ImageDraw.Draw(img), lines, font, H / 2)
    img.save(dest)
    return dest
