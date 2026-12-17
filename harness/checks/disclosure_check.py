"""표시 검사(로드맵 2B, 원칙: AI 표시·광고 표시). 변형 영상 폴더(studio.variants 결과)를 판정한다.

    worker/.venv/bin/python -m harness.checks.disclosure_check <폴더 ...> [--json OUT]

폴더는 변형 한 편(meta.json, caption.txt, video.mp4)이거나 그런 편들을 담은 배치 폴더다.
- disclosure_present: 아래 셋을 모두 지킨 편의 비율(기준 1.0). 메타 disclosure.ad(대가 있음)에 따라 요구 문구가 다르다
  (2026-12-16, 사용자): ad 참이면 AI 배지(rights.AI_BADGE)와 광고 배지(rights.AD_BADGE), 캡션 첫 줄 "AI"·"광고".
  ad 거짓(대가 없는 가상 상품 예시)이면 배지와 캡션 첫 줄 모두 "AI 생성"과 "가상 상품"(rights.VIRTUAL_BADGE)이고,
  배지에 "광고"가 있으면 안 된다.
  1. 메타: disclosure.ai가 참이고, 배지 문구에 요구 문구가 있고, 배지 구간이 영상 0초부터 끝까지다.
  2. 캡션: 첫 줄에 요구 문구가 있다.
  3. 화소: 메타의 배지를 studio.variants.badge_png로 다시 그려, 글자 안쪽 화소(노랑)와 둥근 바탕 화소(어두움)를
     영상 프레임과 비교한다. 초당 SAMPLE_FPS장(0초부터) 모든 표본에서 글자 화소의 TEXT_MATCH 이상이 노랑에 가깝고
     바탕 화소 밝기 90분위가 PILL_MAX 이하여야 한다. 표본 수가 길이에 비해 모자라면(끝이 잘림) 실패다.
문구가 법적으로 충분한지(공정위 지침)는 사람이 정한다. 이 검사는 정한 문구가 빠지지 않았는지만 본다.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from studio.rights import AD_BADGE, AI_BADGE, VIRTUAL_BADGE
from studio.variants import badge_png

THRESHOLDS = {"disclosure_present": 1.0}
AD_TOKENS = {"badge": (AI_BADGE, AD_BADGE), "caption": ("AI", AD_BADGE)}  # 대가 있는 광고
FREE_TOKENS = {"badge": (AI_BADGE, VIRTUAL_BADGE), "caption": (AI_BADGE, VIRTUAL_BADGE)}  # 대가 없는 가상 상품 예시
SAMPLE_FPS = 2
TEXT_MATCH = 0.85  # 표본 하나에서 노랑에 가까워야 하는 글자 화소 비율
YELLOW_DIST = 80  # RGB 거리
PILL_MAX = 110  # 바탕(잉크 #0F172A를 235/255로 덮음, render.reelstyle.TAPE_ALPHA) 화소 밝기 90분위 상한. 흰 화면 위에서도 약 41
YELLOW = np.array([0xF2, 0xC1, 0x4E])


def badge_masks(spec: dict, tmp: Path) -> tuple[tuple[int, int, int, int], np.ndarray, np.ndarray]:
    """(자를 상자 x, y, w, h, 글자 안쪽 마스크, 바탕 마스크). 상자는 둥근 바탕을 감싼다."""
    png = badge_png(tmp / "badge.png", spec)
    rgba = Image.open(png)
    alpha = rgba.getchannel("A")
    x0, y0, x1, y1 = alpha.getbbox()
    arr = np.asarray(rgba.crop((x0, y0, x1, y1))).astype(int)
    text = (alpha.crop((x0, y0, x1, y1)).point(lambda v: 255 if v == 255 else 0))
    text = np.asarray(text.filter(ImageFilter.MinFilter(3))) > 0  # 가장자리(색 섞임·크로마 번짐)를 뺀 글자 안쪽
    text &= np.abs(arr[..., :3] - YELLOW).sum(-1) < 10
    near = np.asarray(Image.fromarray((np.asarray(alpha.crop((x0, y0, x1, y1))) == 255).astype(np.uint8) * 255)
                      .filter(ImageFilter.MaxFilter(9))) > 0
    pill = (arr[..., 3] > 100) & (arr[..., 3] < 255) & ~near
    border = np.asarray(alpha.crop((x0, y0, x1, y1)).filter(ImageFilter.MinFilter(9))) > 0  # 둥근 가장자리 제외
    return (x0, y0, x1 - x0, y1 - y0), text, pill & border


def frames(video: Path, box: tuple[int, int, int, int]) -> list[np.ndarray]:
    x, y, w, h = box
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={SAMPLE_FPS},format=rgb24,crop={w}:{h}:{x}:{y}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
    n = len(raw) // (w * h * 3)
    return [a for a in np.frombuffer(raw[:n * w * h * 3], np.uint8).reshape(n, h, w, 3)]


def duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def check_variant(folder: Path, tmp: Path) -> dict:
    found = []
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8")) if (folder / "meta.json").is_file() else {}
    video = folder / "video.mp4"
    d = meta.get("disclosure") or {}
    badges = d.get("badges") or []
    if not d.get("ai"):
        found.append("메타: disclosure.ai가 참이 아니다")
    tokens = AD_TOKENS if d.get("ad") else FREE_TOKENS
    texts = " ".join(b.get("text", "") for b in badges)
    for token in tokens["badge"]:
        if token not in texts:
            found.append(f"메타: 배지에 {token!r} 없음")
    if not d.get("ad") and AD_BADGE in texts:
        found.append(f"메타: 대가 없는 편인데 배지에 {AD_BADGE!r}")
    seconds = duration(video) if video.is_file() else 0.0
    if not video.is_file():
        found.append("영상 없음")
    for b in badges:
        if b.get("start", 1) > 0 or b.get("end", 0) < seconds - 0.05:
            found.append(f"메타: 배지 {b.get('text')!r} 구간 {b.get('start')}~{b.get('end')}가 0~{seconds:.2f}초를 덮지 않는다")
    lines = (folder / "caption.txt").read_text(encoding="utf-8").splitlines() if (folder / "caption.txt").is_file() else []
    first = lines[0] if lines else ""
    for token in tokens["caption"]:
        if token not in first:
            found.append(f"캡션 첫 줄에 {token!r} 없음")
    samples = []
    if video.is_file():
        for b in badges:
            box, text, pill = badge_masks(b, tmp)
            shots = frames(video, box)
            if len(shots) < int(seconds * SAMPLE_FPS) - 1:
                found.append(f"화소: 표본 {len(shots)}장(길이 {seconds:.2f}초에 모자람)")
            bad = []
            for k, f in enumerate(shots):
                px = f.astype(int)
                match = float((np.abs(px[text] - YELLOW).sum(-1) < YELLOW_DIST).mean()) if text.any() else 0.0
                lum = px[pill] @ np.array([0.299, 0.587, 0.114])
                dark = float(np.percentile(lum, 90)) if len(lum) else 255.0
                samples.append({"t": k / SAMPLE_FPS, "text_match": round(match, 3), "pill_p90": round(dark, 1)})
                if match < TEXT_MATCH or dark > PILL_MAX:
                    bad.append(k / SAMPLE_FPS)
            if bad:
                found.append(f"화소: 배지 {b.get('text')!r}가 {len(bad)}개 표본에서 보이지 않음(처음 {bad[0]:.1f}초, "
                             f"마지막 {bad[-1]:.1f}초)")
    if not badges:
        found.append("메타: 배지 없음")
    return {"name": folder.name, "ok": not found, "problems": found, "seconds": round(seconds, 2), "samples": len(samples),
            "min_text_match": min((s["text_match"] for s in samples), default=0.0),
            "max_pill_p90": max((s["pill_p90"] for s in samples), default=0.0)}


def variant_folders(paths: list[Path]) -> list[Path]:
    out = []
    for p in paths:
        out += [p] if (p / "meta.json").is_file() else sorted(d for d in p.iterdir() if (d / "meta.json").is_file())
    return out


def check(paths: list[Path], tmp: Path, thresholds: dict = THRESHOLDS) -> dict:
    pieces = [check_variant(f, tmp) for f in variant_folders(paths)]
    value = round(sum(p["ok"] for p in pieces) / len(pieces), 4) if pieces else 0.0
    t = THRESHOLDS | thresholds
    metrics = {"disclosure_present": {"value": value, "threshold": t["disclosure_present"],
                                      "passed": value >= t["disclosure_present"]}}
    return {"passed": metrics["disclosure_present"]["passed"], "metrics": metrics, "n": len(pieces), "pieces": pieces}


def main(argv: list[str] | None = None) -> int:
    import tempfile

    parser = argparse.ArgumentParser(description="AI·광고 표시 검사")
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        result = check(args.paths, Path(tmp))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    m = result["metrics"]["disclosure_present"]
    print(f"{'통과' if m['passed'] else '실패'}  disclosure_present = {m['value']} (n = {result['n']})", file=sys.stderr)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
