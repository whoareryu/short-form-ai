"""프레임 합성: 단색 배경 + 장면(블렌더 도식 프레임 또는 화면 캡처 카드) + 덧씌움(훅 띠, 라벨 칩, 자막, 근거 줄).

레퍼런스 구조(차분한 단색 배경, 맨 위 흰 질문 띠, 아래 큰 자막 한 줄, 작은 라벨 칩, 클레이 계통도가 자라남, 아래 작은
출처 줄)를 따르고 색·문구는 우리 것이다. 첫 프레임부터 훅이 큰 제목으로 보이고 TITLE_HOLD초 뒤 위쪽 띠로 옮겨 간다.
프레임은 PIL로 그려 ffmpeg 표준 입력(rawvideo)으로 보낸다. 소리는 음성 트랙을 두 번 재는 loudnorm으로 −14 LUFS에 맞춘다.
"""

import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from devlog import ROOT
from devlog.explainer.timeline import at_time
from render.safezone import CAPTION_CENTER, SAFE_BOTTOM, SAFE_LEFT, SAFE_RIGHT, SAFE_TOP, SAFE_W

W, H, FPS = 1080, 1920, 30
BG = (141, 153, 164)  # 차분한 슬레이트(레퍼런스의 세이지 대신 우리 색)
INK = (28, 31, 36)
WHITE = (255, 255, 255)
CHIP = (32, 36, 43, 232)
ACCENT = (217, 130, 91, 255)  # 클레이 테라코타. 계정 틀은 배경 슬레이트 + 이 강조색 두 가지(레퍼런스 패턴 5)
# 자리는 인스타 릴스 자막 배치 가이드(render.safezone, 사용자 결정 2026-12-27): 글자·카드·마스코트는 안전 영역
# x 152~928·y 210~1600 안, 자막은 자막 띠 980~1120 안, 화면 캡처 카드는 진행 탭 아래부터 자막 띠 위까지(STAGE_Y 가운데).
PILL_H = 82
PILL_Y = SAFE_TOP + 6 + PILL_H // 2  # 훅 띠 가운데(띠 위 끝 216, 안전 영역 위 끝 아래)
SUB_CENTER = CAPTION_CENTER  # 자막 덩어리 가운데(자막 띠 980~1120의 가운데)
SUB_SIZE, SUB_LINE, SUB_WRAP = 58, 70, 720  # 자막 글자·줄 높이·줄 폭(두 줄 테두리 글자가 띠 높이 140, 폭 776 안)
SOURCE_Y = 1468  # 근거 줄 가운데(마스코트 오른쪽, SOURCE_LEFT부터 왼쪽 정렬)
TITLE_Y = 420  # 첫 화면 큰 훅 제목 가운데
TITLE_SIZE, TITLE_LINE, TITLE_WRAP = 92, 114, 700
STAGE_Y = 660  # 화면 캡처 카드 가운데 기본값(진행 탭 아래 ~ 자막 띠 위, 카드 높이 view_h+120이 600 이하)
TITLE_HOLD = 1.3  # 큰 훅 제목이 띠로 옮겨 가기 시작하는 초
MOVE = 0.35
FONT_DIR = Path(os.environ.get("CUTPICK_FONT_DIR", str(Path.home() / "opt" / "fonts")))
FALLBACK = ROOT / "worker" / "assets" / "fonts" / "Pretendard-ExtraBold.otf"


@lru_cache(maxsize=64)
def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    """Pretendard 굵기별(Medium·SemiBold·Bold·ExtraBold). 없으면 저장소의 ExtraBold."""
    path = FONT_DIR / f"Pretendard-{weight}.otf"
    return ImageFont.truetype(str(path if path.is_file() else FALLBACK), size)


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def wrap(text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """낱말 단위로 감싼다(두 줄이면 고르게)."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if f.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) == 2:  # 둘째 줄이 너무 짧으면 고르게 나눈다
        best = min(range(1, len(words)), key=lambda k: abs(f.getlength(" ".join(words[:k]))
                                                           - f.getlength(" ".join(words[k:]))))
        a, b = " ".join(words[:best]), " ".join(words[best:])
        if f.getlength(a) <= max_w and f.getlength(b) <= max_w:
            lines = [a, b]
    return lines


def rounded(size: tuple[int, int], radius: int, fill) -> Image.Image:
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=fill)
    return im


@lru_cache(maxsize=256)
def pill(text: str) -> Image.Image:
    """훅 띠: 흰 둥근 띠에 잉크 글자. 띠가 안전 영역 폭(776)을 넘으면 글자를 34px까지 줄인다."""
    size = 40
    while size > 34 and font("Bold", size).getlength(text) + 64 > SAFE_W:
        size -= 2
    f = font("Bold", size)
    w = int(f.getlength(text)) + 64
    im = rounded((w, PILL_H), PILL_H // 2, (255, 255, 255, 250))
    ImageDraw.Draw(im).text((w / 2, PILL_H / 2), text, font=f, fill=INK, anchor="mm")
    return im


@lru_cache(maxsize=256)
def chip(text: str, accent: bool = False, size: int = 32) -> Image.Image:
    f = font("SemiBold", size)
    w, h = int(f.getlength(text)) + 36, size + 26
    im = rounded((w, h), 14, ACCENT if accent else CHIP)
    ImageDraw.Draw(im).text((w / 2, h / 2), text, font=f, fill=WHITE, anchor="mm")
    return im


TABS_Y = PILL_Y + PILL_H // 2 + 43  # 진행 탭 가운데(훅 띠 아래, 탭 높이 50)


@lru_cache(maxsize=64)
def tab(text: str, state: str, width: int) -> Image.Image:
    """진행 탭 한 칸. state: done(지난 항목) | now(지금 항목) | next(남은 항목)."""
    fill = {"done": (255, 255, 255, 235), "now": ACCENT, "next": (255, 255, 255, 70)}[state]
    ink = {"done": INK, "now": WHITE, "next": (255, 255, 255, 235)}[state]
    im = rounded((width, 50), 25, fill)
    ImageDraw.Draw(im).text((width / 2, 25), text, font=font("SemiBold", 26), fill=ink, anchor="mm")
    return im


@lru_cache(maxsize=256)
def small_chip(text: str) -> Image.Image:
    """코드 이름 같은 보조 라벨(옅은 칩, 작은 글자)."""
    f = font("Medium", 25)
    w, h = int(f.getlength(text)) + 26, 25 + 20
    im = rounded((w, h), 11, (255, 255, 255, 215))
    ImageDraw.Draw(im).text((w / 2, h / 2), text, font=f, fill=INK, anchor="mm")
    return im


def _outlined(lines: list[str], f: ImageFont.FreeTypeFont, stroke: int, line_h: int, shadow: int) -> Image.Image:
    width = max(int(f.getlength(t)) for t in lines) + stroke * 2 + shadow * 4
    height = line_h * len(lines) + stroke * 2 + shadow * 4
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    soft = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(soft)
    d = ImageDraw.Draw(im)
    for k, t in enumerate(lines):
        xy = (width / 2, stroke + shadow * 2 + line_h * k + line_h / 2)
        ds.text((xy[0], xy[1] + 4), t, font=f, fill=(0, 0, 0, 150), anchor="mm", stroke_width=stroke,
                stroke_fill=(0, 0, 0, 150))
        d.text(xy, t, font=f, fill=WHITE, anchor="mm", stroke_width=stroke, stroke_fill=(24, 28, 34, 255))
    soft = soft.filter(ImageFilter.GaussianBlur(shadow))
    soft.alpha_composite(im)
    return soft


@lru_cache(maxsize=128)
def subtitle(text: str) -> Image.Image:
    f = font("Bold", SUB_SIZE)
    return _outlined(wrap(text, f, SUB_WRAP), f, 6, SUB_LINE, 8)


@lru_cache(maxsize=16)
def big_title(text: str) -> Image.Image:
    f = font("ExtraBold", TITLE_SIZE)
    return _outlined(wrap(text, f, TITLE_WRAP), f, 7, TITLE_LINE, 10)


@lru_cache(maxsize=32)
def source_line(text: str) -> Image.Image:
    """근거 줄. 마스코트 오른쪽(SOURCE_LEFT)부터 안전 영역 오른쪽 끝까지에 들게 글자를 20px까지 줄인다."""
    size = 25
    while size > 20 and font("Medium", size).getlength(text) + 32 > SAFE_RIGHT - SOURCE_LEFT:
        size -= 1
    f = font("Medium", size)
    w = int(f.getlength(text)) + 32
    im = rounded((w, 44), 10, (24, 28, 34, 150))
    ImageDraw.Draw(im).text((w / 2, 22), text, font=f, fill=(255, 255, 255, 235), anchor="mm")
    return im


def with_alpha(im: Image.Image, a: float) -> Image.Image:
    if a >= 1:
        return im
    out = im.copy()
    out.putalpha(out.getchannel("A").point(lambda v: int(v * max(a, 0))))
    return out


def paste(frame: Image.Image, im: Image.Image, center: tuple[float, float], alpha: float = 1.0) -> None:
    if alpha <= 0:
        return
    im = with_alpha(im, alpha)
    frame.alpha_composite(im, (int(center[0] - im.width / 2), int(center[1] - im.height / 2)))


CARD_PAD = 60
CARD_RADIUS = 34


@lru_cache(maxsize=16)
def screenshot(path: str, width: int) -> Image.Image:
    im = Image.open(path).convert("RGBA")
    return im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)


@lru_cache(maxsize=16)
def card_shadow(size: tuple[int, int]) -> Image.Image:
    out = Image.new("RGBA", (size[0] + CARD_PAD * 2, size[1] + CARD_PAD * 2), (0, 0, 0, 0))
    ImageDraw.Draw(out).rounded_rectangle((CARD_PAD, CARD_PAD + 18, CARD_PAD + size[0], CARD_PAD + size[1] + 18),
                                          CARD_RADIUS, fill=(20, 24, 30, 120))
    return out.filter(ImageFilter.GaussianBlur(24))


@lru_cache(maxsize=16)
def card_mask(size: tuple[int, int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), CARD_RADIUS, fill=255)
    return mask


QUIET_SHARE = 0.006  # 한 화소줄에서 바탕과 다른 화소 비율이 이 아래면 빈 줄(세로 테두리 몇 개는 허용, 글자는 넘는다)
QUIET_DIFF = 28  # 바탕(줄의 중앙값)과 이만큼 넘게 다르면 다른 화소
GAP = 0.058  # 자를 수 있는 빈 줄 묶음의 최소 높이(카드 폭에 대한 비). 문단 안 줄 사이(폭 520에서 9~18화소)는 못 자르고
#               요소 사이(36화소 넘음)만 자른다. 글줄은 물론 두 줄 문단·표 칸도 가르지 않는다
FADE = 90  # 훑는(스크롤) 카드는 자르는 곳이 매 프레임 움직여 맞출 수 없으니 위아래 끝을 바탕색으로 흐리게


@lru_cache(maxsize=16)
def quiet_rows(path: str, width: int) -> np.ndarray:
    """화소줄마다 글자·요소가 없는 빈 줄인가."""
    a = np.asarray(screenshot(path, width).convert("RGB")).astype(np.int16)
    med = np.median(a, axis=1, keepdims=True)
    busy = (np.abs(a - med).max(axis=2) > QUIET_DIFF).mean(axis=1)
    return busy <= QUIET_SHARE


def gaps(quiet: np.ndarray, width: int) -> list[tuple[int, int]]:
    """요소 사이 빈 줄 묶음 [시작, 끝) 목록(높이가 GAP 이상)."""
    out, y, need = [], 0, round(GAP * width)
    while y < len(quiet):
        if quiet[y]:
            start = y
            while y < len(quiet) and quiet[y]:
                y += 1
            if y - start >= need:
                out.append((start, y))
        y += 1
    return out


def cut_ok(quiet: np.ndarray, width: int, y: int) -> bool:
    """y에서 잘라도 되는가: 캡처 끝이거나 요소 사이 빈 줄 묶음 안."""
    return y <= 0 or y >= len(quiet) or any(a <= y < b for a, b in gaps(quiet, width))


def snap_cut(quiet: np.ndarray, width: int, y: int, step: int, limit: int) -> int:
    """y에서 step 방향(-1 위, +1 아래)으로 limit 안의 가장 가까운 자를 곳. 빈 줄 묶음 가운데 쪽(요소에서 조금 띄움).
    없으면 그대로."""
    if y <= 0 or y >= len(quiet):
        return y
    best = None
    for a, b in gaps(quiet, width):
        margin = min((b - a) // 2, 24)
        cut = min(y, a + margin) if step < 0 else max(y, b - margin)
        if a <= cut < b and 0 <= (y - cut) * -step <= limit:
            if best is None or abs(cut - y) < abs(best - y):
                best = cut
    return y if best is None else best


def edge_kind(quiet: np.ndarray, width: int, y: int) -> str:
    """카드 끝 처리: end(캡처 끝), gap(요소 사이 빈 줄에서 자름), fade(빈 줄이 없어 바탕색으로 흐림)."""
    if y <= 0 or y >= len(quiet):
        return "end"
    return "gap" if cut_ok(quiet, width, y) else "fade"


def crop_box(path: str, width: int, top: int = 0, view_h: int | None = None,
             snap: bool = True) -> tuple[int, int, dict]:
    """카드로 보일 세로 구간(top, bottom)과 끝 처리 {"top", "bottom"}. snap이면 위·아래 끝을 요소 사이 빈 줄로 옮긴다
    (아래는 위로, 위는 아래로 줄여 보이는 높이는 view_h 이하). 빈 줄을 못 찾은 끝과 훑는 중(snap 거짓)인 끝은
    흐린다. 잘린 글줄이 카드 끝에 그대로 보이지 않게 한다."""
    shot = screenshot(path, width)
    h = min(view_h or shot.height, shot.height)
    top = max(0, min(top, shot.height - h))
    bottom = top + h
    quiet = quiet_rows(path, width)
    if snap and h < shot.height:
        limit = h // 3
        top = snap_cut(quiet, width, top, +1, limit)
        bottom = snap_cut(quiet, width, bottom, -1, limit)
    edges = {k: edge_kind(quiet, width, y) for k, y in (("top", top), ("bottom", bottom))}
    if not snap:
        edges = {k: "end" if v == "end" else "fade" for k, v in edges.items()}
    return top, bottom, edges


def card(path: str, width: int, top: int = 0, view_h: int | None = None, snap: bool = True) -> Image.Image:
    """화면 캡처(폭 width)의 top부터 view_h 높이를 둥근 모서리·그림자 카드로. 바깥 여백 CARD_PAD.
    끝은 crop_box대로 빈 줄에 맞추거나 흐린다."""
    shot = screenshot(path, width)
    top, bottom, edges = crop_box(path, width, top, view_h, snap)
    im = shot.crop((0, top, width, bottom))
    fade_edges(im, edges["top"] == "fade", edges["bottom"] == "fade")
    im.putalpha(card_mask(im.size))
    out = card_shadow(im.size).copy()
    out.alpha_composite(im, (CARD_PAD, CARD_PAD))
    return out


def fade_edges(im: Image.Image, top: bool, bottom: bool) -> None:
    """잘린 위·아래 끝 FADE 화소를 그 띠의 바탕색(중앙값)으로 덮어 간다(끝 줄은 바탕색만)."""
    a = np.asarray(im.convert("RGB")).astype(np.float32)
    n = min(FADE, a.shape[0] // 3)
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None, None]  # 0 = 안쪽 그대로, 1 = 끝 바탕색
    if bottom:
        bg = np.median(a[-n:].reshape(-1, 3), axis=0)
        a[-n:] = a[-n:] * (1 - ramp) + bg * ramp
    if top:
        bg = np.median(a[:n].reshape(-1, 3), axis=0)
        a[:n] = a[:n] * ramp[::-1] + bg * (1 - ramp[::-1])
    im.paste(Image.fromarray(a.astype(np.uint8)).convert("RGBA"))


MASCOT_W = 140  # 싹둑이 폭(화면 폭의 13%)
MASCOT_H = 200  # 싹둑이 높이(실제 그림 140×199)
# 왼쪽 아래(사용자 결정 2026-12-18)를 안전 영역 안으로 옮김(2026-12-27): 상자(움직임·여백 포함)가 x 152~, 아래 끝 1600 안,
# 자막 띠(~1120) 아래, 근거 줄 왼쪽
MASCOT_X = SAFE_LEFT + 8
MASCOT_TOP = SAFE_BOTTOM - 8 - MASCOT_H
SOURCE_LEFT = MASCOT_X + MASCOT_W + 8 + 16  # 근거 줄 왼쪽 끝(마스코트 상자 오른쪽 끝에서 16 띄움)
BOB, BOB_PERIOD = 6, 2.5  # 숨쉬듯 위아래로(화소, 초). 카드 영상 5초 안에 두 번 돌아 이음매 없이 반복한다
MASCOT_MARGIN = 8  # 겹침 판정 때 마스코트 상자 둘레에 더 보는 여백
MASCOT_DIFF = 24  # 바탕과 이만큼 넘게 다른 화소는 글·요소(QUIET_DIFF보다 엄격하게)


def bob(t: float) -> int:
    """t초의 위쪽 오프셋(0~BOB)."""
    return round(BOB * (0.5 - 0.5 * np.cos(2 * np.pi * t / BOB_PERIOD)))


def mascot_box(x: int, top: int, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """움직임 전체와 여백을 덮는 마스코트 상자(x0, y0, x1, y1)."""
    return (x - MASCOT_MARGIN, top - BOB - MASCOT_MARGIN, x + size[0] + MASCOT_MARGIN, top + size[1] + MASCOT_MARGIN)


def busy_pixels(frame: Image.Image, box: tuple[int, int, int, int], background: Image.Image | tuple) -> int:
    """마스코트를 얹기 전 프레임에서 상자 안의 글·요소 화소 수(바탕과 MASCOT_DIFF 넘게 다른 화소). 0이어야 겹치지 않는다.
    background는 바탕색 하나 또는 프레임과 같은 크기의 바탕 그림."""
    a = np.asarray(frame.convert("RGB").crop(box)).astype(np.int16)
    if isinstance(background, Image.Image):
        b = np.asarray(background.convert("RGB").crop(box)).astype(np.int16)
    else:
        b = np.array(background[:3], dtype=np.int16)
    return int((np.abs(a - b).max(axis=-1) > MASCOT_DIFF).sum())


def big_hook(topic: dict) -> bool:
    """첫 화면에 훅을 큰 제목으로 띄우는가(기본: 첫 장면이 title). 그러면 첫 문장 자막은 따로 띄우지 않는다."""
    return bool(topic.get("big_hook", topic["scenes"][0]["kind"] == "title"))


class Reel:
    """주제 + 시간표 + 장면 재료(도식 프레임 폴더)로 프레임을 그린다."""

    def __init__(self, topic: dict, timeline: dict, diagram_dirs: dict[int, Path], base: Path,
                 mascot: Image.Image | None = None):
        self.topic, self.tl, self.dirs, self.base = topic, timeline, diagram_dirs, base
        self.mascot = mascot  # 왼쪽 아래 구석의 싹둑이(RGBA). 얹기 전 프레임마다 상자 안이 비었는지 mascot_log에 적는다
        self.mascot_log = None
        if mascot is not None:
            self.mascot_log = {"box": list(mascot_box(MASCOT_X, MASCOT_TOP, mascot.size)), "size": list(mascot.size),
                               "frames": 0, "busy_max": 0, "busy_frames": 0, "worst_t": None}
        self.anchors = {n: json.loads((d / "anchors.json").read_text(encoding="utf-8")) for n, d in diagram_dirs.items()}

    def scene_at(self, t: float) -> int:
        return max(s["index"] for s in self.tl["scenes"] if s["from"] <= t + 1e-6)

    def image(self, rel: str) -> str:
        from devlog.explainer.captures import resolve

        return str(resolve(rel))

    def frame(self, t: float, overlays: bool = True) -> Image.Image:
        """t초 프레임. overlays가 거짓이면 장면(도식·라벨·화면)만(카드뉴스 그림용)."""
        frame = Image.new("RGBA", (W, H), BG + (255,))
        n = self.scene_at(t)
        scene, timing = self.topic["scenes"][n], self.tl["scenes"][n]
        local = t - timing["from"]
        if scene["kind"] in ("title", "screen"):  # title은 첫 장면용 화면 캡처
            self.draw_screen(frame, scene, timing, local)
        else:
            self.draw_diagram(frame, scene, timing, n, local)
        if not overlays:
            return frame.convert("RGB")
        for c in scene.get("chips", []):  # 장면에 고정된 칩(화면 좌표)
            a = ease((local - at_time(c.get("at", 0), timing, self.tl["lines"])) / 0.2)
            paste(frame, chip(c["text"], c.get("accent", False), c.get("size", 32)), (c["x"], c["y"]), a)
        self.draw_hook(frame, t)
        self.draw_progress(frame, t)
        self.draw_subtitle(frame, t)
        if self.topic.get("source") and t >= TITLE_HOLD + MOVE:
            src = source_line(self.topic["source"])
            paste(frame, src, (SOURCE_LEFT + src.width / 2, SOURCE_Y))
        if self.mascot is not None:
            self.draw_mascot(frame, t)
        return frame.convert("RGB")

    def draw_mascot(self, frame, t) -> None:
        log = self.mascot_log
        busy = busy_pixels(frame, tuple(log["box"]), BG)
        log["frames"] += 1
        if busy:
            log["busy_frames"] += 1
            if busy > log["busy_max"]:
                log["busy_max"], log["worst_t"] = busy, round(t, 3)
        frame.alpha_composite(self.mascot, (MASCOT_X, MASCOT_TOP - bob(t)))

    def draw_pair(self, frame, scene, timing, local) -> None:
        """입력 화면 → 결과 화면을 한 화면에(레퍼런스 공통 패턴 4). 둘째 카드는 조금 늦게 들어온다."""
        width, cy = scene.get("width", 420), scene.get("y", STAGE_Y)
        view_h = scene.get("view_h")
        for k, rel in enumerate(scene["images"]):
            appear = at_time(scene.get("second_at", 0.5), timing, self.tl["lines"]) if k else 0.0
            a = ease((local - appear) / 0.3)
            if a <= 0:
                continue
            im = card(self.image(rel), width, 0, view_h)
            x = W / 2 + (k * 2 - 1) * (width / 2 + 34)
            paste(frame, im, (x, cy + (1 - a) * 30), a)
        arrow = chip("→", True, 40)
        paste(frame, arrow, (W / 2, cy), ease((local - at_time(scene.get("second_at", 0.5), timing,
                                                                       self.tl["lines"]) + 0.1) / 0.2))

    def draw_screen(self, frame, scene, timing, local) -> None:
        if scene.get("images"):
            return self.draw_pair(frame, scene, timing, local)
        dur = timing["to"] - timing["from"]
        width = scene.get("width", 700)
        zoom = 1.0 + 0.045 * ease(local / max(dur, 0.1)) if scene.get("push", True) else 1.0
        view_h = scene.get("view_h")  # 긴 캡처는 위에서 아래로 훑는다(카드 안 보이는 높이)
        full_h = screenshot(self.image(scene["image"]), width).height
        top = 0
        scrolling = bool(view_h and full_h > view_h and scene.get("scroll", 1.0))
        if scrolling:
            top = int((full_h - view_h) * ease(local / max(dur, 0.1)) * scene.get("scroll", 1.0))
        card_im = card(self.image(scene["image"]), width, top, view_h, snap=not scrolling)
        if zoom != 1.0:
            card_im = card_im.resize((round(card_im.width * zoom), round(card_im.height * zoom)), Image.BILINEAR)
        cy = scene.get("y", STAGE_Y)
        first = timing["index"] == 0  # 첫 프레임부터 화면이 보여야 한다(첫 1초 훅)
        rise = 0 if first or not scene.get("rise", True) else (1 - ease(local / 0.35)) * 40
        paste(frame, card_im, (W / 2, cy + rise), 1.0 if first else ease(local / 0.25))
        for box in scene.get("focus", []):  # 카드 안 강조 테두리(캡처 좌표 비율)
            a = ease((local - at_time(box.get("at", 0), timing, self.tl["lines"])) / 0.25)
            if a <= 0:
                continue
            x0 = W / 2 - card_im.width / 2 + CARD_PAD * zoom + box["box"][0] * width * zoom
            y0 = cy + rise - card_im.height / 2 + CARD_PAD * zoom + (box["box"][1] * width - top) * zoom
            x1 = x0 + box["box"][2] * width * zoom
            y1 = y0 + box["box"][3] * width * zoom
            ov = Image.new("RGBA", frame.size, (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle((x0, y0, x1, y1), 18, outline=ACCENT[:3] + (int(255 * a),), width=7)
            frame.alpha_composite(ov)

    def draw_diagram(self, frame, scene, timing, n, local) -> None:
        folder = self.dirs[n]
        k = min(round(local * FPS), self.anchors[n]["frames"] - 1)
        png = folder / f"{k:05d}.png"
        if not png.is_file():  # 미리보기는 마지막 프레임만 렌더한다
            pngs = sorted(folder.glob("0*.png"))
            png = pngs[-1] if pngs else png
        if png.is_file():
            with Image.open(png) as im:
                frame.alpha_composite(im.convert("RGBA"))
        for node in scene["nodes"]:
            if not node.get("label"):
                continue
            x, y, s = self.anchors[n]["nodes"][node["id"]][k]
            if s < 0.8:
                continue
            appear = at_time(node.get("at", 0), timing, self.tl["lines"]) + 0.3
            a = ease((local - appear) / 0.2)
            im = chip(node["label"], node.get("accent", False))
            sub = small_chip(node["sub"]) if node.get("sub") else None
            side = node.get("side", "below")
            gap = node.get("dx", 78)
            if side == "right":
                cx, cy = x + gap + im.width / 2, y + node.get("dy", 0)
            elif side == "left":
                cx, cy = x - gap - im.width / 2, y + node.get("dy", 0)
            else:
                cx, cy = x + node.get("dx", 0) if "dx" in node else x, y + node.get("dy", 110 if side == "below" else -110)
            if sub is not None and side in ("right", "left"):
                cx_sub = cx - im.width / 2 + im.width + 10 + sub.width / 2 if side == "right" else cx - im.width / 2 - 10 - sub.width / 2
                paste(frame, sub, (cx_sub, cy), a)
            elif sub is not None:
                paste(frame, sub, (cx, cy + im.height / 2 + sub.height / 2 + 6), a)
            paste(frame, im, (cx, cy), a)

    def draw_hook(self, frame, t) -> None:
        hook = self.topic["hook"]
        if t < TITLE_HOLD + MOVE and big_hook(self.topic):
            m = ease((t - TITLE_HOLD) / MOVE)
            title = big_title(hook)
            if m < 1:
                y = TITLE_Y + (PILL_Y - TITLE_Y) * m
                scale = 1 - 0.55 * m
                im = title.resize((max(1, round(title.width * scale)), max(1, round(title.height * scale))))
                paste(frame, im, (W / 2, y), 1 - m)
            paste(frame, pill(hook), (W / 2, PILL_Y), m)
        else:
            paste(frame, pill(hook), (W / 2, PILL_Y))

    def draw_progress(self, frame, t) -> None:
        """레퍼런스 공통 패턴 2: 지금 몇 번째 항목인지 계속 보여 준다(훅이 띠로 옮겨 간 뒤부터)."""
        tabs = self.topic.get("progress") or []
        if not tabs or t < TITLE_HOLD + MOVE * 0.5:
            return
        lines = self.tl["lines"]
        starts = [lines[p["at"]]["start"] for p in tabs]
        now = max([k for k, s0 in enumerate(starts) if s0 <= t + 1e-6], default=-1)
        width, gap = (min(220, (SAFE_W - 12 * (len(tabs) - 1)) // len(tabs)), 12)
        x0 = W / 2 - (width * len(tabs) + gap * (len(tabs) - 1)) / 2
        a = ease((t - TITLE_HOLD - MOVE * 0.5) / 0.25)
        for k, p in enumerate(tabs):
            state = "now" if k == now else "done" if k < now else "next"
            paste(frame, tab(f"{k + 1} {p['label']}", state, width), (x0 + k * (width + gap) + width / 2, TABS_Y), a)

    def draw_subtitle(self, frame, t) -> None:
        for line in self.tl["lines"]:
            if line["index"] == 0 and big_hook(self.topic):
                continue  # 훅 문장은 큰 제목·띠가 이미 보여 준다
            if line["shown_from"] <= t < line["shown_to"]:
                im = subtitle(line["text"])
                a = ease((t - line["shown_from"]) / 0.12)
                paste(frame, im, (W / 2, SUB_CENTER + (1 - a) * 14), a)


COMPRESS = "acompressor=threshold=-22dB:ratio=2.5:attack=5:release=120"
LIMIT = "alimiter=limit=0.8:attack=3:release=60:level=disabled"  # 약 −1.9 dBFS


def integrated(path: Path, af: str = "anull") -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", f"{af},ebur128",
                        "-f", "null", "-"], capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


def loudnorm(voice: Path, dest: Path, target: float = -14.0) -> Path:
    """음성을 −14 LUFS로: 약한 압축 → 이득 → 리미터. 리미터가 깎은 만큼 이득을 더해 최대 세 번 맞춘다
    (음성은 봉우리가 커서 loudnorm 한 번으로는 최고 크기 제한에 걸려 −15 LUFS 언저리에 머문다)."""
    gain = target - integrated(voice, COMPRESS)
    for _ in range(3):
        af = f"{COMPRESS},volume={gain:.2f}dB,{LIMIT}"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(voice), "-af", af, "-ar", "48000", str(dest)],
                       check=True)
        got = integrated(dest)
        if abs(got - target) <= 0.3:
            break
        gain += target - got
    return dest


def encode(reel: Reel, audio: Path, dest: Path) -> Path:
    total = reel.tl["total"]
    frames = round(total * FPS)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", f"{frames / FPS:.3f}",
           "-movflags", "+faststart", "-map_metadata", "-1", str(dest)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for k in range(frames):
            proc.stdin.write(reel.frame(k / FPS).tobytes())
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 인코딩 실패")
    return dest
