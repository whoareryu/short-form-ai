"""카드뉴스 한 묶음 만들기(고정 게시물용, 모든 장 같은 비율).

    worker/.venv/bin/python -m devlog.explainer.cards devlog/explainer/topics/cards-01-what.yaml --out DIR [--no-motion] [--reels DIR]
        [--no-judge] [--no-codex]

틀(docs/design/reels-reference.md 3장 08·09의 구조만, 색·문구는 우리 것): 위는 슬레이트 바탕의 시연(화면 캡처 카드나
릴스의 클레이 도식), 아래는 미색 바탕에 번호 원 + 제목 1~2줄 + 강조색 부제 1줄 + 본문 2~3줄, 맨 아래 계정과 진행 막대.
색은 릴스와 같은 두 가지(슬레이트, 테라코타). 장마다 정보 하나.
결과: slide-01.png…, 도식 장은 slide-NN.mp4(무음, 도식이 자라나는 짧은 반복 영상)도, caption.txt, dm.txt(댓글 키워드·DM 문안), cards.json,
judge.json(화면 캡처·도식 자른 끝 처리·OCR 글 대조·codex, judge.run_cards).

도식 그림은 그 릴스 주제의 시간표·블렌더 렌더(캐시)를 다시 쓴다(`diagram: {reel: <주제 id>, scene: <번호>}`).
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from devlog.explainer import blender, compose, timeline
from devlog.explainer.captures import resolve
from devlog.explainer.topic import TOPICS, caption_text, dm_text, load, problems

CW, CH = 1080, 1350  # 4:5(docs/design/reels-reference.md, 사용자 결정 2026-12-18)
TOP = 700  # 위 시연 영역 높이. 아래 글(제목 2줄 + 부제 + 본문 4줄)이 계정 줄에 닿지 않는 높이
TEXT_BOTTOM = CH - 110  # 본문 마지막 줄 아래 끝의 한계(계정·진행 막대 위)
PAPER = (245, 242, 236)
INK = compose.INK
GRAY = (84, 90, 98)
ACCENT = compose.ACCENT[:3]
ACCOUNT = "@cutpick.ai"
MOTION_SECONDS = 5.0  # 도식 장 영상 길이(마지막 1.5초는 다 자란 모습)
FPS = 30
DARK = 60  # 도식 이름표(먹색 칩·글자)로 보는 밝기. 바탕·그림자·블록은 이보다 밝다
EDGE_MARGIN = 12  # 도식을 자른 끝에서 이만큼 안쪽까지 이름표가 없어야 한다(잘린 이름표 방지)


def wrap_lines(text: str, f, max_w: int) -> list[str]:
    out = []
    for para in text.split("\n"):
        out += compose.wrap(para, f, max_w) if para.strip() else []
    return out


def footer(d: ImageDraw.ImageDraw, k: int, n: int) -> None:
    d.text((80, CH - 70), "CutPick", font=compose.font("Bold", 30), fill=INK, anchor="lm")
    d.text((80 + compose.font("Bold", 30).getlength("CutPick") + 16, CH - 70), ACCOUNT,
           font=compose.font("Medium", 26), fill=GRAY, anchor="lm")
    seg, gap, x1 = 46, 8, CW - 80
    x0 = x1 - n * seg - (n - 1) * gap
    for i in range(n):
        x = x0 + i * (seg + gap)
        d.rounded_rectangle((x, CH - 76, x + seg, CH - 64), 6, fill=ACCENT if i <= k else (214, 209, 200))


def layout(slide: dict, k: int, n: int, visual: Image.Image | None) -> Image.Image:
    im = Image.new("RGB", (CW, CH), PAPER)
    top = Image.new("RGBA", (CW, TOP), compose.BG + (255,))
    if visual is not None:
        v = visual.copy()
        v.thumbnail((CW - 60, TOP - 40), Image.LANCZOS)
        top.alpha_composite(v.convert("RGBA"), ((CW - v.width) // 2, (TOP - v.height) // 2))
    im.paste(top.convert("RGB"), (0, 0))
    d = ImageDraw.Draw(im)
    y = TOP + 70
    badge = slide.get("badge", str(k + 1))
    fb = compose.font("Bold", 30)
    bw = max(64, int(fb.getlength(badge)) + 34)
    d.rounded_rectangle((80, y - 32, 80 + bw, y + 32), 32, fill=ACCENT)
    d.text((80 + bw / 2, y), badge, font=fb, fill=(255, 255, 255), anchor="mm")
    ft = compose.font("Bold", 58 if k else 66)
    tx = 80 + bw + 24
    lines = wrap_lines(slide["title"], ft, CW - tx - 70)
    body = wrap_lines(slide.get("body", ""), compose.font("Medium", 34), CW - 160)
    if len(lines) > 2 or len(body) > 4:  # 잘라 버리지 않고 멈춘다(글을 줄인다)
        raise ValueError(f"{k + 1}장 글이 넘친다: 제목 {len(lines)}줄(최대 2), 본문 {len(body)}줄(최대 4)")
    for i, line in enumerate(lines):
        d.text((tx, y + i * 74), line, font=ft, fill=INK, anchor="lm")
    y += 74 * min(len(lines), 2) + 26
    if slide.get("sub"):
        d.text((80, y), slide["sub"], font=compose.font("SemiBold", 36), fill=ACCENT, anchor="lm")
        y += 66
    fbody = compose.font("Medium", 34)
    for line in body:
        d.text((80, y), line, font=fbody, fill=GRAY, anchor="lm")
        y += 52
    if body and y - 52 + 22 > TEXT_BOTTOM:
        raise ValueError(f"{k + 1}장 본문이 계정 줄에 닿는다")
    footer(d, k, n)
    return im


class DiagramSource:
    """릴스 주제의 도식 장면 하나를 장면만(덧씌움 없이) 그린다."""

    def __init__(self, reel_id: str, scene: int, plan_for):
        topic = load(TOPICS / f"{reel_id}.yaml")
        self.tl = plan_for(topic)
        timing = self.tl["scenes"][scene]
        spec = blender.spec_for(topic["scenes"][scene], timing, self.tl["lines"])
        self.timing = timing
        self.frames = spec["frames"]
        self.folder = blender.render(spec, Path.home() / ".cache" / "cutpick-explainer" / "blender")
        self.full = (self.folder / f"{self.frames - 1:05d}.png").is_file() and (self.folder / "00000.png").is_file()
        self.reel = compose.Reel(topic, self.tl, {scene: self.folder}, Path("."))

    def still(self, crop) -> Image.Image:
        return self.at(self.timing["to"] - self.timing["from"] - 0.5 / FPS, crop)

    def at(self, local: float, crop) -> Image.Image:
        im = self.reel.frame(self.timing["from"] + local, overlays=False)
        return im.crop(tuple(crop)) if crop else im


def planner(reels: Path | None = None):
    """릴스 주제 → 시간표. 만든 릴스 폴더(reels/*/meta.json)가 있으면 그 시간표를 그대로 써서 음성을 다시 합성하지
    않고 그 릴스의 블렌더 캐시를 쓴다. 없으면 릴스와 같은 시드(make.SeededVoice)로 음성 길이를 잰다."""
    made = {}
    for meta in sorted(reels.glob("*/meta.json")) if reels else []:
        m = json.loads(meta.read_text(encoding="utf-8"))
        if "timeline" in m and (meta.parent / "reel.mp4").is_file():  # 미리보기 폴더는 빼고 만든 릴스만
            made[m["topic"]] = m["timeline"]
    voice = []

    def plan_for(topic: dict) -> dict:
        if topic["id"] in made:
            return made[topic["id"]]
        from devlog.explainer.make import SeededVoice, load_voice

        if not voice:
            voice.append(load_voice()[0])
        return timeline.plan(topic, SeededVoice(voice[0], topic.get("voice_seed", 0)).seconds)

    return plan_for


def diagram_edges(frames: list[Image.Image], crop) -> dict:
    """도식 자른 끝 처리: end(그림 끝), clear(자른 끝), cut(어느 프레임에서든 끝에서 EDGE_MARGIN 안에 이름표가 있음:
    자른 끝이면 잘리고 그림 끝이면 붙어 있다). 카메라가 움직이므로 정지 화면만이 아니라 카드 영상이 지나는 프레임 몇 장을 함께 본다."""
    out = {}
    for im in frames:
        a = np.asarray(im.convert("L"))
        h, w = a.shape
        x0, y0, x1, y1 = crop or (0, 0, w, h)
        bands = {"top": (y0 <= 0, a[y0:y0 + EDGE_MARGIN, x0:x1]), "bottom": (y1 >= h, a[y1 - EDGE_MARGIN:y1, x0:x1]),
                 "left": (x0 <= 0, a[y0:y1, x0:x0 + EDGE_MARGIN]), "right": (x1 >= w, a[y0:y1, x1 - EDGE_MARGIN:x1])}
        for k, (at_end, band) in bands.items():
            kind = "cut" if (band < DARK).mean() > 0.001 else ("end" if at_end else "clear")
            if out.get(k) != "cut":
                out[k] = kind
    return out


def visual_for(slide: dict, plan_for, sources: dict):
    if "image" in slide:
        width = slide.get("width", 520)
        return compose.card(str(resolve(slide["image"])), width, slide.get("top", 0), slide.get("view_h", 640)), None
    if "diagram" in slide:
        key = (slide["diagram"]["reel"], slide["diagram"]["scene"])
        if key not in sources:
            sources[key] = DiagramSource(*key, plan_for)
        src = sources[key]
        return src.still(slide["diagram"].get("crop")), src
    return None, None


def motion(slide: dict, k: int, n: int, src: DiagramSource, dest: Path) -> Path:
    """도식이 자라나는 모습을 MOTION_SECONDS초 무음 영상으로(장면 길이를 그 안에 맞추고 끝 1.5초는 멈춤)."""
    crop = slide["diagram"].get("crop")
    span = src.timing["to"] - src.timing["from"]
    frames = round(MOTION_SECONDS * FPS)
    grow = frames - round(1.5 * FPS)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{CW}x{CH}", "-r", str(FPS),
           "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
           str(dest)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(frames):
            local = min(f / grow, 1.0) * (span - 0.5 / FPS)
            proc.stdin.write(layout(slide, k, n, src.at(local, crop)).tobytes())
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 카드 영상 인코딩 실패")
    return dest


def make(topic_path: Path, out: Path, with_motion: bool = True, reels: Path | None = None, judge: bool = True,
         codex: bool = True) -> dict:
    topic = load(topic_path)
    issues = problems(topic)
    if issues:
        raise ValueError("문장·구조 규칙 위반:\n- " + "\n- ".join(issues))
    out.mkdir(parents=True, exist_ok=True)
    plan_for = planner(reels)
    slides, sources, n = [], {}, len(topic["slides"])
    for k, slide in enumerate(topic["slides"]):
        visual, src = visual_for(slide, plan_for, sources)
        png = out / f"slide-{k + 1:02d}.png"
        layout(slide, k, n, visual).save(png)
        row = {"slide": k + 1, "png": png.name, "title": slide["title"]}
        if "image" in slide:  # 화면 캡처 끝 처리(gap·end·fade). 잘린 글줄이 끝에 보이지 않는지 판정이 본다
            row["edges"] = compose.crop_box(str(resolve(slide["image"])), slide.get("width", 520), slide.get("top", 0),
                                            slide.get("view_h", 640))[2]
        if src is not None:  # 도식 자른 끝(end·clear, cut이면 판정 실패)
            span = src.timing["to"] - src.timing["from"] - 0.5 / FPS
            row["edges"] = diagram_edges([src.at(span * q, None) for q in (0.25, 0.5, 0.75, 1.0)],
                                         slide["diagram"].get("crop"))
        if with_motion and src is not None and src.full:
            row["mp4"] = motion(slide, k, n, src, out / f"slide-{k + 1:02d}.mp4").name
        slides.append(row)
    (out / "caption.txt").write_text(caption_text(topic), encoding="utf-8")
    (out / "dm.txt").write_text(dm_text(topic), encoding="utf-8")
    info = {"topic": topic["id"], "size": [CW, CH], "slides": slides}
    (out / "cards.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    if judge:
        from devlog.explainer import judge as judging

        edges = {str(r["slide"]): r["edges"] for r in slides if "edges" in r}
        info["judge"] = judging.run_cards(out, topic, edges, codex)
    return info


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="카드뉴스 한 묶음 만들기")
    p.add_argument("topic", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--no-motion", action="store_true")
    p.add_argument("--reels", type=Path, help="만든 릴스 결과 폴더들의 부모(meta.json 시간표를 다시 쓴다)")
    p.add_argument("--no-judge", action="store_true")
    p.add_argument("--no-codex", action="store_true")
    args = p.parse_args(argv)
    try:
        info = make(args.topic, args.out, not args.no_motion, args.reels, not args.no_judge, not args.no_codex)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    print(json.dumps(info, ensure_ascii=False))
    return 0 if info.get("judge", {}).get("pass", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
