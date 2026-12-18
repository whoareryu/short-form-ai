"""설명 릴스 판정: 기계 검사 → 화면 글 OCR 대조 → codex 교차검증. 하나라도 실패면 통과가 아니다.

1. 형식: 1080×1920, 30fps, 길이 MAX_SECONDS(20초) 이하(하드 기준), 소리 −14 LUFS ±1.
2. 음성·자막: `harness.checks.explainer_check`(promo_check와 같은 함수·기준값)를 하위 프로세스로(devlog는 harness를
   import하지 않는다).
3. 화면 글: `devlog.ocrcheck`(자막 단위 일치 0.8, 웹 오류 문구).
4. 마스코트: 구석 싹둑이 상자(움직임·여백 포함) 안에 얹기 전 프레임의 글·요소 화소가 한 프레임이라도 있으면 실패
   (`mascot_check`, 기록은 meta.json의 mascot, 모든 프레임을 본다).
5. codex: `devlog.codexgate`의 접촉 시트·판정 함수. 근거 없는 '오탈자·대본 불일치' 지적은 한 번 다시 받고, 그래도
   남으면 그 지적만 뺀다(codexgate.review와 같은 규칙). 다시 만들기는 하지 않는다(사람·에이전트가 주제를 고친다).
결과는 폴더의 judge.json.
"""

import json
import subprocess
import sys
from pathlib import Path

from devlog import ROOT, codexgate, ocrcheck
from devlog.explainer.timeline import MAX_SECONDS
from render import sfx

KIND = "CutPick 서비스 설명 릴스(기능·이용 방법·구조·데이터 흐름을 클레이 도식과 실제 화면으로 설명, 음성 있음)"
LUFS = (-15.0, -13.0)


def probe(video: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    s = data["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"width": s["width"], "height": s["height"], "fps": round(int(num) / int(den), 3),
            "seconds": float(data["format"]["duration"])}


def ocr_timeline(meta: dict) -> list[dict]:
    """화면에 떠야 하는 글: 훅 띠(영상 내내)와 자막(문장마다). 큰 훅 제목이면 첫 문장은 제목·띠가 보여 준다."""
    tl = meta["timeline"]
    items = [{"from": 0.0, "to": tl["total"], "text": meta["hook"]}]
    for line in tl["lines"]:
        if line["index"] == 0 and meta["big_hook"]:
            continue
        items.append({"from": line["shown_from"], "to": line["shown_to"], "text": line["text"]})
    return items


def form_check(video: Path) -> dict:
    p = probe(video)
    loud = sfx.loudness(video)
    problems = []
    if (p["width"], p["height"]) != (1080, 1920):
        problems.append(f"크기 {p['width']}×{p['height']}")
    if abs(p["fps"] - 30) > 0.01:
        problems.append(f"프레임 {p['fps']}")
    if p["seconds"] > MAX_SECONDS:
        problems.append(f"길이 {p['seconds']:.2f}초 > {MAX_SECONDS}초")
    if loud["lufs"] is None or not LUFS[0] <= loud["lufs"] <= LUFS[1]:
        problems.append(f"소리 크기 {loud['lufs']} LUFS")
    return {"passed": not problems, "problems": problems, **p, **loud}


def voice_check(folder: Path) -> dict:
    out = folder / "explainer_check.json"
    done = subprocess.run([sys.executable, "-m", "harness.checks.explainer_check", str(folder / "reel.mp4"),
                           str(folder / "meta.json"), "--json", str(out)], cwd=ROOT, capture_output=True, text=True)
    if not out.is_file():
        return {"passed": False, "error": (done.stdout + done.stderr)[-600:]}
    data = json.loads(out.read_text(encoding="utf-8"))
    return {"passed": data["passed"], "failed": data["failed"],
            "metrics": {k: {"value": v["value"], "passed": v["passed"], "threshold": v.get("threshold")}
                        for k, v in data["metrics"].items()},
            "not_applicable": data["not_applicable"]}


def mascot_check(log: dict | None, frames: int | None = None) -> dict:
    """마스코트 겹침 기록 → 판정. 기록이 없거나, 본 프레임 수가 frames보다 적거나, 상자 안에 글·요소 화소가 있으면 실패."""
    if not log:
        return {"passed": False, "issues": ["마스코트 기록이 없다(구석 싹둑이를 얹지 않았다)"]}
    issues = []
    if frames is not None and log["frames"] < frames:
        issues.append(f"마스코트 상자를 {log['frames']}/{frames} 프레임만 봤다")
    if log["busy_frames"]:
        issues.append(f"마스코트 상자 {log['box']}가 글·요소와 겹친다: {log['busy_frames']}프레임, 최대 {log['busy_max']}화소"
                      f"(t={log['worst_t']})")
    return {"passed": not issues, "issues": issues, **log}


def codex_check(folder: Path, meta: dict, ocr_report, judge=codexgate.judge_with_codex) -> dict:
    video = folder / "reel.mp4"
    items = ocr_timeline(meta)
    texts = {"hook": meta["hook"], "narration": [line["text"] for line in meta["timeline"]["lines"]],
             "timeline": [{"from": round(i["from"], 2), "to": round(i["to"], 2), "text": i["text"]} for i in items],
             "caption": (folder / "caption.txt").read_text(encoding="utf-8"),
             "ocr_check": [{"scene": c.scene, "text": c.expected, "match": c.ok} for c in ocr_report.scenes]}
    sheet = codexgate.contact_sheet(video, folder / "sheet.jpg", [], items)
    audio = codexgate.audio_facts(video, True)
    verdict = judge(sheet, texts, audio, KIND)
    rejudged, dropped = 0, []
    if not verdict.passed and verdict.groundless:
        rejudged = 1
        verdict = judge(sheet, texts, audio, KIND, note=verdict.groundless)
    if not verdict.passed and verdict.groundless:
        rest = [i for i in verdict.issues if i not in verdict.groundless]
        dropped = verdict.groundless
        verdict = codexgate.Verdict(not rest, rest)
    return {"passed": verdict.passed, "issues": verdict.issues, "rejudged": rejudged, "dropped": dropped}


def run(folder: Path, codex: bool = True) -> dict:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    video = folder / "reel.mp4"
    result = {"form": form_check(video), "voice": voice_check(folder)}
    result["mascot"] = mascot_check(meta.get("mascot"), round(meta["timeline"]["total"] * 30))
    try:
        report = ocrcheck.check(video, ocr_timeline(meta), probe(video)["seconds"])
        issues = ocrcheck.issues(report)
        result["ocr"] = {"passed": not issues, "issues": issues,
                         "scenes": [{"scene": c.scene, "at": c.at, "score": c.score, "text": c.expected}
                                    for c in report.scenes]}
    except ocrcheck.OcrError as e:
        report, result["ocr"] = None, {"passed": False, "issues": [str(e)]}
    if codex and report is not None:
        try:
            result["codex"] = codex_check(folder, meta, report)
        except codexgate.CodexError as e:
            result["codex"] = {"passed": False, "issues": [], "error": str(e)}
    elif codex:
        result["codex"] = {"passed": False, "issues": [], "error": "OCR 실패로 codex를 부르지 않았다"}
    else:
        result["codex"] = {"passed": False, "issues": [], "error": "codex를 건너뛰었다(--no-codex)"}
    result["failed"] = [k for k in ("form", "voice", "mascot", "ocr", "codex") if not result[k]["passed"]]
    result["pass"] = not result["failed"]
    (folder / "judge.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


CARDS_KIND = ("CutPick 서비스 카드뉴스(정지 이미지 캐러셀, 장마다 1080×1350). 접촉 시트의 칸은 시각이 아니라 장 순서이고 "
              "칸의 '#n'은 n번째 장이다. timeline의 from·to는 장 번호다. '첫 2초'는 첫 장(표지)이 넘기지 않게 붙잡는지로 본다. "
              "소리가 없는 것이 정상이다. 위쪽 그림의 화면 캡처는 실제 서비스 화면이라 그 안의 작은 글자는 대본과 비교하지 않는다")


def card_sheet(pngs: list[Path], dest: Path, cols: int = 4, cell: int = 360) -> Path:
    """카드 장들을 한 장의 접촉 시트로(칸 왼쪽 위에 #n)."""
    from PIL import Image, ImageDraw

    from devlog.explainer.cards import CH, CW
    from devlog.explainer.compose import font

    h = round(cell * CH / CW)
    rows = -(-len(pngs) // cols)
    sheet = Image.new("RGB", (cols * cell, rows * h), (0, 0, 0))
    draw = ImageDraw.Draw(sheet)
    for k, png in enumerate(pngs):
        x, y = (k % cols) * cell, (k // cols) * h
        sheet.paste(Image.open(png).convert("RGB").resize((cell, h)), (x, y))
        draw.rectangle((x, y, x + 70, y + 40), fill=(0, 0, 0))
        draw.text((x + 8, y + 4), f"#{k + 1}", font=font("Bold", 28), fill=(255, 230, 0))
    sheet.save(dest, quality=88)
    return dest


def cards_ocr(folder: Path, slides: list[dict], read=ocrcheck.rapidocr_read) -> dict:
    """장마다 OCR로 읽어 제목·부제·본문이 각각 ocrcheck.THRESHOLD 이상 맞는지, 웹 오류 문구가 없는지."""
    rows, issues = [], []
    for k, slide in enumerate(slides, 1):
        lines = read(folder / f"slide-{k:02d}.png")
        parts = [slide[key] for key in ("title", "sub", "body") if slide.get(key)]
        for part in parts:
            s = ocrcheck.score(part, lines)
            rows.append({"slide": k, "text": part, "score": round(s, 3)})
            if s < ocrcheck.THRESHOLD:
                issues.append(f"{k}장 글 일치 {s:.2f} < {ocrcheck.THRESHOLD}: {part}")
        for line in ocrcheck.error_lines(lines, parts):
            issues.append(f"{k}장에 오류 문구: {line}")
    return {"passed": not issues, "issues": issues, "parts": rows}


def cards_codex(folder: Path, topic: dict, ocr: dict, judge=codexgate.judge_with_codex) -> dict:
    pngs = sorted(folder.glob("slide-*.png"))
    sheet = card_sheet(pngs, folder / "sheet.jpg")
    slides = topic["slides"]
    texts = {"hook": slides[0]["title"],
             "timeline": [{"from": k, "to": k, "text": " / ".join(s[key] for key in ("title", "sub", "body") if s.get(key))}
                          for k, s in enumerate(slides, 1)],
             "caption": (folder / "caption.txt").read_text(encoding="utf-8"),
             "ocr_check": [{"scene": r["slide"], "text": r["text"], "match": r["score"] >= ocrcheck.THRESHOLD}
                           for r in ocr["parts"]]}
    audio = {"sound": "없음(카드뉴스)"}
    verdict = judge(sheet, texts, audio, CARDS_KIND)
    rejudged, dropped = 0, []
    if not verdict.passed and verdict.groundless:
        rejudged = 1
        verdict = judge(sheet, texts, audio, CARDS_KIND, note=verdict.groundless)
    if not verdict.passed and verdict.groundless:
        rest = [i for i in verdict.issues if i not in verdict.groundless]
        dropped = verdict.groundless
        verdict = codexgate.Verdict(not rest, rest)
    return {"passed": verdict.passed, "issues": verdict.issues, "rejudged": rejudged, "dropped": dropped}


def cards_mascot(mascots: dict | None, n: int) -> dict:
    """장마다(PNG와 mp4 모든 프레임) 마스코트 상자 안에 얹기 전 글·요소 화소가 없어야 한다. 기록이 빠진 장도 실패."""
    mascots = mascots or {}
    issues = [f"{k}장 마스코트 기록이 없다" for k in range(1, n + 1) if str(k) not in mascots]
    issues += [f"{k}장 마스코트 상자 {m['box']}가 글·요소와 겹친다: {m['busy_frames']}/{m['frames']}프레임, 최대 {m['busy_max']}화소"
               for k, m in mascots.items() if m["busy_frames"]]
    issues += [f"{k}장 마스코트 상자를 본 프레임이 없다" for k, m in mascots.items() if m["frames"] < 1]
    return {"passed": not issues, "issues": issues, "slides": mascots}


def run_cards(folder: Path, topic: dict, edges: dict, codex: bool = True, mascots: dict | None = None) -> dict:
    """카드뉴스 판정: 자른 끝 처리(잘린 글줄·이름표가 끝에 보이지 않게: 화면 캡처는 gap·end·fade, 도식은 end·clear만)
    → 마스코트 겹침 → OCR → codex. judge.json."""
    bad = {k: v for k, v in edges.items() if set(v.values()) - {"gap", "end", "fade", "clear"}}
    result = {"edges": {"passed": not bad, "slides": edges}, "mascot": cards_mascot(mascots, len(topic["slides"]))}
    try:
        result["ocr"] = cards_ocr(folder, topic["slides"])
    except ocrcheck.OcrError as e:
        result["ocr"] = {"passed": False, "issues": [str(e)], "parts": []}
    if not codex:
        result["codex"] = {"passed": False, "issues": [], "error": "codex를 건너뛰었다(--no-codex)"}
    else:
        try:
            result["codex"] = cards_codex(folder, topic, result["ocr"])
        except codexgate.CodexError as e:
            result["codex"] = {"passed": False, "issues": [], "error": str(e)}
    result["failed"] = [k for k in ("edges", "mascot", "ocr", "codex") if not result[k]["passed"]]
    result["pass"] = not result["failed"]
    (folder / "judge.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
