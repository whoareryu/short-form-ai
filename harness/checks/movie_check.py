"""영화 홍보 쇼츠 검사(docs/design/movie-promo.md 5장). studio.movie가 만든 작품 결과 폴더 하나를 판정한다.

    worker/.venv/bin/python -m harness.checks.movie_check <결과 폴더> [--json OUT] [--threshold 이름=값]

- movie_variants: 영상과 meta가 모두 있는 편 수(기준 3)
- movie_hooks_distinct: 편마다 hook이 다르다(1이면 참)
- movie_first_distinct: 편마다 첫 장면 사진이 다르다(1이면 참)
- movie_facts: 영화 규칙(studio.movie.fact_problems)을 지킨 편 비율
- total_seconds: 실제 영상 길이가 15~30초인 편 비율
- rights_manifest: 입력 사진 전부가 권리 기록 규칙을 지키고 기록 뒤 바뀌지 않았다(meta의 sha256과도 같다)
결말 노출·얼굴 가림·문구 어색함은 사람이 본다.
"""

import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from studio import ROOT
from studio.movie import MovieInfo, fact_problems
from studio.rights import load_manifest

from harness.checks.rights_check import check as rights_check

THRESHOLDS = {"movie_variants": 3, "movie_hooks_distinct": 1, "movie_first_distinct": 1, "movie_facts": 1.0, "total_seconds": 1.0,
              "rights_manifest": 1.0}
MIN_SECONDS, MAX_SECONDS = 15.0, 30.0


def duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def check(folder: Path, today: date, thresholds: dict = THRESHOLDS, root: Path = ROOT) -> dict:
    metas = sorted(folder.glob("*.meta.json"))
    pieces, problems = [], {}
    for m in metas:
        video = m.with_name(m.name.removesuffix(".meta.json") + ".mp4")
        meta = json.loads(m.read_text(encoding="utf-8"))
        found = [] if video.is_file() else ["영상 없음"]
        facts = fact_problems(meta["storyboard"], MovieInfo.model_validate(meta["movie"]))
        seconds = duration(video) if video.is_file() else 0.0
        if not MIN_SECONDS <= seconds <= MAX_SECONDS:
            found.append(f"길이 {seconds:.1f}초")
        pieces.append({"name": video.name, "hook": meta["hook"], "first": meta["storyboard"]["scenes"][0]["photo"], "facts_ok": not facts,
                       "seconds_ok": MIN_SECONDS <= seconds <= MAX_SECONDS, "exists": video.is_file()})
        if found + facts:
            problems[video.name] = found + facts
    photos = {p["path"]: p["sha256"] for m in metas for p in json.loads(m.read_text(encoding="utf-8"))["photos"]}
    rights = rights_check(load_manifest(), [root / p for p in photos], today, root=root)
    records = {r.get("path"): r for r in load_manifest()}
    changed = [p for p, sha in photos.items() if records.get(p, {}).get("sha256") not in (None, sha)]
    rights_ok = rights["passed"] and not changed and bool(photos)
    if not rights_ok:
        problems["rights"] = list(rights["problems"].items()) + [f"{p}: meta와 sha256 다름" for p in changed] + (
            [] if photos else ["입력 사진 기록 없음"])
    n = len(pieces)
    values = {
        "movie_variants": sum(p["exists"] for p in pieces),
        "movie_hooks_distinct": int(n > 0 and len({p["hook"] for p in pieces}) == n),
        "movie_first_distinct": int(n > 0 and len({p["first"] for p in pieces}) == n),
        "movie_facts": round(sum(p["facts_ok"] for p in pieces) / n, 4) if n else 0.0,
        "total_seconds": round(sum(p["seconds_ok"] for p in pieces) / n, 4) if n else 0.0,
        "rights_manifest": 1.0 if rights_ok else 0.0,
    }
    t = THRESHOLDS | thresholds
    metrics = {k: {"value": v, "threshold": t[k], "passed": v >= t[k]} for k, v in values.items()}
    failed = [k for k, m in metrics.items() if not m["passed"]]
    return {"passed": not failed, "failed": failed, "thresholds": t, "metrics": metrics, "pieces": pieces,
            "problems": problems}


def _threshold(text: str) -> tuple[str, float]:
    name, _, value = text.partition("=")
    if name not in THRESHOLDS:
        raise argparse.ArgumentTypeError(f"모르는 지표: {name}")
    return name, float(value)


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description="영화 홍보 쇼츠 검사")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--threshold", type=_threshold, action="append", default=[])
    args = parser.parse_args(argv)
    result = check(args.folder, today or date.today(), dict(args.threshold))
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    for name, m in result["metrics"].items():
        print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}", file=sys.stderr)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
