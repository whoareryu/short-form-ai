"""3A 게시 판정(로드맵 5장 3A, 설계 docs/design/commerce-3a-posting.md 7장): posts.json과 게시 전 검사 기록을 대조한다.

    worker/.venv/bin/python -m harness.checks.post_check [--base devlog/out] [--since YYYY-MM-DD] [--date YYYY-MM-DD]
        [--json OUT]

대상은 --since(없으면 처음)부터 --date(기본 오늘, 한국 시간)까지의 posts.json 기록이다.
- posts_published: source가 var-로 시작하고 removed_at이 없는 기록 수
- posts_ungated: var- 기록(내린 것 포함, 올라간 적이 있으므로) 가운데 gate.jsonl에 같은 source의 pass 참 기록이 없거나,
  게시 폴더 beforeafter/<날짜>/reel.mp4·caption.txt의 sha256이 그 기록의 video_sha256·caption_sha256과 다른 수
- daily_extra: 날짜마다 var- 기록 수의 최댓값과 날짜마다 kind beforeafter 기록 수의 최댓값 중 큰 값(둘 다 기준 이하)
gate.jsonl 한 줄(설계 4.2): {"at", "batch", "row", "source", "pass", "failed", "metrics", "video_sha256", "caption_sha256"}.
하나라도 실패하면 종료 코드 1이다.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devlog.reelqueue import POSTED, POSTS  # noqa: E402
from devlog.sources import KST  # noqa: E402

# 통과 기준. 여기 한곳에만 둔다. 지표 이름·기준은 docs/plans/commerce-ax-roadmap.md 5장 3A가 원본이다.
THRESHOLDS = {
    "posts_published": 7,  # 최솟값
    "posts_ungated": 0,  # 최댓값
    "daily_extra": 1,  # 최댓값
}
PREFIX = "var-"  # 변형 대기열 앞머리(설계 9장 D3)
GATE = "gate.jsonl"  # 게시 전 검사 기록(설계 4.2)


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _records(base: Path) -> list[dict]:
    try:
        data = json.loads((base / POSTS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _gates(base: Path) -> dict[str, list[dict]]:
    """source -> pass 참 검사 기록들. 읽지 못하는 줄은 건너뛴다."""
    out: dict[str, list[dict]] = {}
    try:
        lines = (base / GATE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            g = json.loads(line)
        except ValueError:
            continue
        if isinstance(g, dict) and g.get("pass") is True and isinstance(g.get("source"), str):
            out.setdefault(g["source"], []).append(g)
    return out


def _ungated(base: Path, r: dict, gates: dict[str, list[dict]]) -> str | None:
    passed = gates.get(r.get("source"), [])
    if not passed:
        return "pass 참 검사 기록 없음"
    folder = base / POSTED / r["date"]
    video, caption = _sha256(folder / "reel.mp4"), _sha256(folder / "caption.txt")
    if video is None or caption is None:
        return "게시 폴더에 reel.mp4·caption.txt 없음"
    if not any(g.get("video_sha256") == video and g.get("caption_sha256") == caption for g in passed):
        return "게시 파일 sha256이 검사 기록과 다름"
    return None


def check(base: Path, since: str | None = None, today: str | None = None, thresholds: dict = THRESHOLDS) -> dict:
    t = THRESHOLDS | thresholds
    today = today or datetime.now(KST).date().isoformat()
    records = [r for r in _records(base) if isinstance(r.get("date"), str)
               and (since is None or r["date"] >= since) and r["date"] <= today]
    var = [r for r in records if (r.get("source") or "").startswith(PREFIX)]
    published = [r for r in var if not r.get("removed_at")]
    gates = _gates(base)
    ungated = {r.get("media_id") or f"{r['date']} {r['source']}": f"{r['date']} {r['source']}: {why}"
               for r in var if (why := _ungated(base, r, gates))}
    var_max = max(Counter(r["date"] for r in var).values(), default=0)
    ba_max = max(Counter(r["date"] for r in records if r.get("kind") == "beforeafter").values(), default=0)
    extra = max(var_max, ba_max)
    metrics = {
        "posts_published": {"value": len(published), "passed": len(published) >= t["posts_published"],
                            "threshold": t["posts_published"]},
        "posts_ungated": {"value": len(ungated), "passed": len(ungated) <= t["posts_ungated"],
                          "threshold": t["posts_ungated"], "n": len(var), "posts": ungated},
        "daily_extra": {"value": extra, "passed": extra <= t["daily_extra"], "threshold": t["daily_extra"],
                        "var_max": var_max, "beforeafter_max": ba_max},
    }
    failed = [name for name, m in metrics.items() if not m["passed"]]
    return {"passed": not failed, "failed": failed, "thresholds": t, "since": since, "date": today, "metrics": metrics}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="3A 게시를 판정한다(실패가 있으면 종료 코드 1)")
    parser.add_argument("--base", type=Path, default=ROOT / "devlog" / "out")
    parser.add_argument("--since", type=date.fromisoformat, help="이날부터 센다(3A 첫 게시일, 없으면 처음부터)")
    parser.add_argument("--date", type=date.fromisoformat, help="검사일(기본 오늘, 한국 시간). 이날까지 센다")
    parser.add_argument("--json", type=Path, help="결과 JSON을 쓸 곳(없으면 표준 출력)")
    args = parser.parse_args(argv)
    result = check(args.base, args.since.isoformat() if args.since else None,
                   args.date.isoformat() if args.date else None)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
        for name, m in result["metrics"].items():
            print(f"{'통과' if m['passed'] else '실패'}  {name} = {m['value']}")
    else:
        print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
