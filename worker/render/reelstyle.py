"""릴스 화면 글자 체계: 사진 홍보 영상(promo.py)과 devlog·studio 릴스가 같이 쓰는 1080×1920 투명 PNG.

서비스 화면과 같은 계열(오프화이트 #F8FAFC, 잉크 #0F172A, 어두운 미리보기 #0B0F17, 강조 #2563EB, 브랜드 노랑
#F2C14E)로 그린다. 글자는 왼쪽 정렬이고, 사진 위 글자는 줄마다 글자 폭만큼의 "테이프"(직사각형 바탕)에 얹어 어떤 사진
위에서도 읽히게 한다. 훅·자막·꼬리표 모두 잉크 테이프에 밝은 글자(크기로만 구분), 끝 카드는 잉크 단색 화면이다.
강조색(파랑)은 강조 낱말·선·막대에만 쓴다.
외곽선·가로 띠·둥근 그림자 카드를 쓰지 않는다. 글자와 테이프는 인스타 릴스 자막 배치 가이드(render.safezone,
사용자 지시 2026-12-27)의 안전 영역 x 152~928·y 210~1600 안에만 두고, 아래 자막은 자막 띠(위에서 980~1120px) 안에 넣는다.
자막은 글자를 줄이지 않고(58px) 한 줄에 드는 조각으로 시간을 나눠 띄운다(caption_cues, 사용자 결정 2026-12-27).

글꼴: Pretendard ExtraBold(제목, git 포함), Pretendard SemiBold(자막·보조), JetBrains Mono Medium(숫자·시각·계정).
뒤 둘은 worker/scripts/fetch_fonts.sh로 받고(SIL OFL 1.1), 없으면 ExtraBold로 그린다.
"""

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from plan.subtitles import Cue, chunk_sentence, has_word
from render.overlays import HOOK_BAND, H, W, _clean, _wrap
from render.safezone import CAPTION_CENTER, CAPTION_H, SAFE_LEFT, SAFE_RIGHT

FONTS = Path(__file__).resolve().parent.parent / "assets/fonts"
FONT_FILES = {"display": "Pretendard-ExtraBold.otf", "text": "Pretendard-SemiBold.otf",
              "mono": "JetBrainsMono-Medium.ttf"}

INK = (15, 23, 42)
DECK = (11, 15, 23)
PAPER = (248, 250, 252)
COBALT = (37, 99, 235)
COBALT_HI = (96, 165, 250)
BRAND = (242, 193, 78)
MUTED = (100, 116, 139)  # 밝은 바탕 위 보조 글자
LINE = (226, 232, 240)  # 밝은 바탕 위 가는 선
SOFT = (203, 213, 225)  # 어두운 바탕 위 보조 글자
WHITE = (255, 255, 255)

TAPE_PAD = (18, 12)  # 테이프가 글자 밖으로 나가는 폭(가로, 세로)
MARGIN = SAFE_LEFT + TAPE_PAD[0]  # 글자 왼쪽 끝(170). 테이프는 안전 영역 왼쪽 끝(152)부터
RIGHT_SAFE = W - SAFE_RIGHT  # 글자·테이프의 오른쪽 여백(152, 오른쪽 버튼 줄과 안전 영역 밖)
TAPE_GAP = 6  # 테이프 줄 사이
TAPE_ALPHA = 235  # 잉크 테이프 불투명도
BOTTOM_CENTER = round(CAPTION_CENTER)  # 아래 자막 덩어리의 세로 가운데(1050). 덩어리는 자막 띠 980~1120 안(caption_fit)
CAPTION_SIZE = 58  # 자막 글자 크기. 한 줄(높이 84)이 자막 띠(140)에 든다. 긴 문장은 줄이지 않고 한 줄 조각으로 나눈다
CAPTION_MIN = 42  # 조각을 나누지 않고 그린 긴 자막만 띠에 들게 여기까지 줄인다(caption_fit의 안전장치)
CAPTION_CHARS = 40  # 조각 한 줄 글자 수 상한(실제 한계는 글꼴로 잰 폭 caption_one_line, 58px SemiBold로 한글 약 14자)
TOP_CENTER = 372  # 위 자막: 인스타 위 UI(약 280px까지) 아래, 훅 자리(160~460) 안이라 사진 자리(460~)를 가리지 않는다
TAG_TOP = 730  # 표시 꼬리표 윗변(훅·위 자막 아래, 눈높이 띠 620~720 아래). 왼쪽 열에 위부터 법적 표시, "AI 음성"
TAG_STEP = 66  # 꼬리표 한 줄 간격(TAG_SIZE 꼬리표 높이보다 조금 넓게)
TAG_SIZE = 34  # 표시 꼬리표 글자 크기(가상 상품·AI 음성 표시, 2026-12-17 30·28에서 키움)
END_RULE_Y = 900  # 끝 카드 코발트 선 위치(표시 꼬리표 TAG_TOP 아래)
HOOK_TOP_MIN = 300  # 훅 첫 줄 윗변의 최소(인스타 위 UI 아래)
END_FOOT_Y = 1240  # 끝 카드 아래쪽 한 줄(만든 곳·계정) 윗변


@lru_cache(maxsize=64)
def font(role: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONTS / FONT_FILES[role]
    if not path.is_file():
        path = FONTS / FONT_FILES["display"]
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


def mono_or_text(text: str, size: int) -> ImageFont.FreeTypeFont:
    """숫자·영문만이면 JetBrains Mono, 한글이 섞이면 Pretendard SemiBold(Mono에 한글이 없다)."""
    return font("mono" if text.isascii() else "text", size)


DEPENDENT = ("수", "것", "때", "줄", "적", "듯", "만큼")  # 의존명사: 앞 낱말과 떼어 줄을 넘기지 않는다
JOSA = ("", "이", "가", "을", "를", "은", "는", "도", "만", "에", "로", "으로", "에서", "이다", "예요", "이에요", "처럼", "이라")
AUXILIARY = ("있", "없", "하", "되")  # 보조 용언 첫 글자(있어서·없다·하는·되는)
DEMONSTRATIVE = ("이", "그", "저", "이런", "그런", "저런")  # 지시어: 뒤 낱말과 떼어 줄 끝에 남기지 않는다


def _bad_break(word: str) -> bool:
    """이 낱말 앞에서 줄을 바꾸면 어색한가: 의존명사(+조사)나 보조 용언으로 시작한다."""
    word = word.strip("\"'“”‘’()[]")
    return any(word == d + j for d in DEPENDENT for j in JOSA) or word.startswith(AUXILIARY)


def _dangling(word: str) -> bool:
    """이 낱말 뒤에서 줄을 바꾸면 어색한가: 지시어(이·그·저)가 줄 끝에 홀로 남는다("니트 늙는 건 이 / 순서 때문이에요")."""
    return word.strip("\"'“”‘’()[]") in DEMONSTRATIVE


def awkward_break(prev: str, word: str) -> bool:
    """두 낱말 사이에서 자막 조각을 나누면 어색한가(caption_cues가 chunk_sentence에 넘긴다).
    앞 낱말이 문장부호(쉼표·마침표 등)로 끝나면 어디서든 나눠도 된다."""
    if prev.rstrip("\"'“”‘’)]").endswith((",", ".", "!", "?", "…", "~")):
        return False
    return _bad_break(word) or _dangling(prev)


def balance(lines: list[str], text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """두 줄로 나뉜 한 문단은 두 줄 길이가 가장 비슷한 띄어쓰기에서 다시 나눈다(뒷줄에 낱말 하나만 남지 않게).
    의존명사·보조 용언 앞과 지시어 뒤는 피하고(벌점 max_w의 1/4), 쉼표 뒤를 고른다(가산점 max_w의 1/10)."""
    if len(lines) != 2 or "\n" in text:
        return lines
    words = text.split()
    splits = [(k, " ".join(words[:k]), " ".join(words[k:])) for k in range(1, len(words))]
    fits = [s for s in splits if max(f.getlength(p) for p in s[1:]) <= max_w]
    if not fits:
        return lines

    def score(split: tuple[int, str, str]) -> float:
        k, head, tail = split
        return (max(f.getlength(head), f.getlength(tail))
                + max_w / 4 * (_bad_break(words[k]) or _dangling(words[k - 1])) - max_w / 10 * head.endswith(","))

    return list(min(fits, key=score)[1:])


def sentence_end(text: str) -> str:
    """화면 글자(훅·자막)의 문장 끝 모양을 하나로: 끝 마침표 한 개는 뺀다(물음표·느낌표·말줄임은 둔다). 음성 대본은
    그대로 두고 화면에 그릴 때만 쓴다."""
    text = text.rstrip()
    return text[:-1].rstrip() if text.endswith(".") and not text.endswith("..") else text


def fit(text: str, role: str, max_w: int, max_lines: int, size: int, min_size: int) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """max_lines 줄 안에 들 때까지 글자를 줄인다. 가장 작은 크기로도 넘치면 뒷줄을 버린다. 두 줄은 길이를 맞춘다."""
    while True:
        f = font(role, size)
        lines = _wrap(text, f, max_w)
        if len(lines) <= max_lines or size <= min_size:
            return f, balance(lines[:max_lines], text, f, max_w)
        size = max(min_size, size - 4)


def _canvas() -> Image.Image:
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def _ink_box(f: ImageFont.FreeTypeFont) -> tuple[int, int]:
    """한글 글자 높이(위, 아래). 줄마다 같은 높이의 테이프를 그리려고 대표 글자로 잰다."""
    _, top, _, bottom = f.getbbox("한Ag")
    return top, bottom


def tape_block(draw: ImageDraw.ImageDraw, lines: list[str], f: ImageFont.FreeTypeFont, x: int, center_y: float,
               bg: tuple, colorize) -> list[tuple[float, float]]:
    """줄마다 글자 폭만큼의 테이프(bg)를 깔고 글자를 그린다. 덩어리의 세로 가운데가 center_y. 줄마다 그린 자리."""
    top, bottom = _ink_box(f)
    pad_x, pad_y = TAPE_PAD
    tape_h = bottom - top + 2 * pad_y
    total = len(lines) * tape_h + (len(lines) - 1) * TAPE_GAP
    y = center_y - total / 2
    origins = []
    for line in lines:
        draw.rectangle((x, y, x + f.getlength(line) + 2 * pad_x, y + tape_h - 1), fill=bg)
        ox, oy = x + pad_x, y + pad_y - top
        cx = ox
        for part, color in colorize(line):
            draw.text((cx, oy), part, font=f, fill=color)
            cx += f.getlength(part)
        origins.append((ox, oy))
        y += tape_h + TAPE_GAP
    return origins


def block_height(f: ImageFont.FreeTypeFont, n: int) -> int:
    top, bottom = _ink_box(f)
    return n * (bottom - top + 2 * TAPE_PAD[1]) + (n - 1) * TAPE_GAP


def hook_png(text: str, dest: Path, top: int = HOOK_BAND[0]) -> Path:
    """훅: 잉크 테이프에 밝은 글자(큰 제목), 왼쪽 정렬, 두 줄까지, 위에 강조색 짧은 선. 훅 자리(top부터 HOOK_BAND
    두께) 위에서부터 놓되 인스타 위 UI를 피해 HOOK_TOP_MIN보다 위로 올리지 않는다."""
    img = _canvas()
    f, lines = fit(sentence_end(_clean(text)), "display", W - MARGIN - RIGHT_SAFE - 2 * TAPE_PAD[0], 2, 80, 52)
    height = block_height(f, len(lines))
    draw = ImageDraw.Draw(img)
    start = max(top, HOOK_TOP_MIN)
    draw.rectangle((MARGIN - TAPE_PAD[0], start, MARGIN - TAPE_PAD[0] + 63, start + 5), fill=COBALT)  # 끝 카드와 같은 짧은 선
    tape_block(draw, lines, f, MARGIN - TAPE_PAD[0], start + 18 + height / 2, INK + (TAPE_ALPHA,), lambda line: [(line, PAPER)])
    img.save(dest)
    return dest


def _emphasis(text: str, words: list[str], base: tuple, hit: tuple):
    parts = sorted({p for w in words if has_word(text, w) for p in w.split()}, key=len, reverse=True)

    def colorize(line: str) -> list[tuple[str, tuple]]:
        out = []
        for i, word in enumerate(line.split(" ")):
            found = next((p for p in parts if word.startswith(p)), "")
            out += [(" " if i else "", base), (found, hit), (word[len(found):], base)]
        return [(s, c) for s, c in out if s]
    return colorize


CAPTION_W = W - MARGIN - RIGHT_SAFE - 2 * TAPE_PAD[0]  # 자막 한 줄 글자 폭(테이프가 안전 영역 안에 들게)


def caption_fit(clean: str) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """자막 글꼴과 줄. 한 줄 조각(caption_cues)이면 CAPTION_SIZE 한 줄이다. 나누지 않은 긴 자막만 두 줄까지, 덩어리
    높이가 자막 띠 높이(CAPTION_H) 안에 들 때까지 CAPTION_MIN까지 줄이고, 그래도 넘치면 뒷줄을 버린다."""
    size = CAPTION_SIZE
    while True:
        f = font("text", size)
        lines = _wrap(clean, f, CAPTION_W)
        if (len(lines) <= 2 and block_height(f, len(lines)) <= CAPTION_H) or size <= CAPTION_MIN:
            return f, balance(lines[:2], clean, f, CAPTION_W)
        size = max(CAPTION_MIN, size - 4)


def caption_clean(text: str) -> str:
    """조각 나누기가 넣은 줄바꿈은 풀고 끝 마침표를 뺀 화면 자막 글."""
    return sentence_end(" ".join(_clean(text).split()))


def caption_one_line(text: str) -> bool:
    """자막 글이 CAPTION_SIZE 글자로 한 줄 폭(CAPTION_W) 안에 드는가."""
    return font("text", CAPTION_SIZE).getlength(caption_clean(text)) <= CAPTION_W


def caption_cues(text: str, start: float, end: float, words=None) -> list[Cue]:
    """자막 문장을 한 줄(CAPTION_SIZE 폭 안) 조각으로 나누고 start~end를 글자 수(또는 낱말 시각) 비율로 나눈다.
    의존명사·보조 용언 앞과 지시어 뒤에서는 나누지 않는다(awkward_break)."""
    return chunk_sentence(text, start, end, words, max_chars=CAPTION_CHARS, max_lines=1, fits=caption_one_line,
                          breaks=awkward_break)


def draw_caption(draw: ImageDraw.ImageDraw, text: str, emphasis_words: list[str], center_y: float = BOTTOM_CENTER,
                 bg: tuple = INK + (TAPE_ALPHA,), hit: tuple = COBALT_HI) -> list[tuple[float, float]]:
    """자막 테이프를 그린다(왼쪽 끝은 안전 영역 왼쪽 끝). caption_png와 devlog 장면이 같이 쓴다."""
    clean = caption_clean(text)
    f, lines = caption_fit(clean)
    return tape_block(draw, lines, f, MARGIN - TAPE_PAD[0], center_y, bg, _emphasis(clean, emphasis_words, PAPER, hit))


def caption_png(text: str, emphasis_words: list[str], dest: Path, center_y: int = BOTTOM_CENTER) -> Path:
    """자막: 잉크 테이프에 밝은 글자(강조 낱말은 밝은 강조색), 왼쪽 정렬, 두 줄까지. 오른쪽 버튼 열을 비운다."""
    img = _canvas()
    draw_caption(ImageDraw.Draw(img), text, emphasis_words, center_y)
    img.save(dest)
    return dest


def end_card_png(title: str, sub: str, dest: Path, foot: str = "") -> Path:
    """끝 카드: 화면 전체 잉크(뒤 장면이 조금 비친다), 강조색 짧은 선, 큰 제목(흰), 보조 글(연회색), 아래 한 줄(foot)."""
    img = Image.new("RGBA", (W, H), INK + (236,))
    draw = ImageDraw.Draw(img)
    draw.rectangle((MARGIN, END_RULE_Y, MARGIN + 64, END_RULE_Y + 6), fill=COBALT)
    y = END_RULE_Y + 64
    if title.strip():
        f, lines = fit(_clean(title), "display", W - MARGIN - RIGHT_SAFE, 2, 112, 56)
        top, bottom = _ink_box(f)
        for line in lines:
            draw.text((MARGIN, y - top), line, font=f, fill=WHITE)
            y += round((bottom - top) * 1.3)
        y += 20
    if sub.strip():
        f, lines = fit(_clean(sub), "text", W - MARGIN - RIGHT_SAFE, 3, 50, 34)
        top, bottom = _ink_box(f)
        for line in lines:
            draw.text((MARGIN, y - top), line, font=f, fill=SOFT)
            y += round((bottom - top) * 1.45)
    if foot.strip():
        _draw_foot(draw, foot)
    img.save(dest)
    return dest


def _draw_foot(draw: ImageDraw.ImageDraw, text: str) -> None:
    text = _clean(text)
    f, lines = fit(text, "mono" if text.isascii() else "text", W - MARGIN - RIGHT_SAFE, 2, 34, 26)
    top, bottom = _ink_box(f)
    y = END_FOOT_Y
    draw.line((MARGIN, y - 28, W - RIGHT_SAFE - 1, y - 28), fill=(51, 65, 85), width=2)  # 끝 화소 899(상자 오른쪽 900)
    for line in lines:
        draw.text((MARGIN, y - top), line, font=f, fill=SOFT)
        y += round((bottom - top) * 1.5)


def foot_png(text: str, dest: Path) -> Path:
    """끝 카드 아래쪽 한 줄만 그린 투명 PNG(끝 카드 위에 덧씌운다: 만든 곳·계정)."""
    img = _canvas()
    _draw_foot(ImageDraw.Draw(img), text)
    img.save(dest)
    return dest


def tag_png(text: str, dest: Path, top: int = TAG_TOP, left: int | None = None, size: int = TAG_SIZE,
            fg: tuple = PAPER) -> Path:
    """작은 표시 꼬리표: 반투명 잉크 직사각형(모서리 4px)에 한 줄. left가 없으면 가운데."""
    img = _canvas()
    draw = ImageDraw.Draw(img)
    f = font("display", size)
    l, t, r, b = draw.textbbox((0, 0), text, font=f)
    pad_x, pad_y = TAPE_PAD
    box_w, box_h = r - l + 2 * pad_x, b - t + 2 * pad_y
    x0 = (W - box_w) // 2 if left is None else left
    draw.rounded_rectangle((x0, top, x0 + box_w, top + box_h), radius=4, fill=INK + (TAPE_ALPHA,))
    draw.text((x0 + pad_x - l, top + pad_y - t), text, font=f, fill=fg)
    img.save(dest)
    return dest
