"""README 진행 현황 채우기: `<!-- progress:start -->`와 `<!-- progress:end -->` 사이만 다시 쓴다.

내용은 시작일(2026-12-01)부터 며칠째인지, 머지된 PR 수, 최근 7일(한국 날짜 기준, 오늘 포함) 머지된 PR(번호 큰 순, 최대 15개)이다.
PR 목록은 `gh pr list --state merged`(GH_TOKEN 또는 GITHUB_TOKEN 환경)로 받거나, 테스트·오프라인에서는 `--prs-json` 파일로 준다.
같은 입력이면 같은 출력이고, 영역 내용이 그대로면 파일을 쓰지 않는다.

    python3 harness/tools/update_readme_progress.py [--readme README.md] [--today YYYY-MM-DD] [--prs-json FILE] [--repo OWNER/NAME]
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
START = date(2026, 12, 1)
KST = ZoneInfo("Asia/Seoul")
BEGIN, END = "<!-- progress:start -->", "<!-- progress:end -->"
RECENT_DAYS = 7
RECENT_MAX = 15
DEFAULT_REPO = "whoareryu/short-form-ai"
# 제목이 링크·태그·HTML로 읽히지 않게 앞에 역슬래시를 붙일 문자(문서 그래프 검사 check_star도 링크·태그를 센다)
ESCAPE = set("\\`*_[]()#<>|!")


def fetch_prs(repo: str) -> list[dict]:
    out = subprocess.run(
        ["gh", "pr", "list", "--repo", repo, "--state", "merged", "--limit", "10000", "--json", "number,title,mergedAt"],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)


def escape(text: str) -> str:
    return "".join("\\" + c if c in ESCAPE else c for c in " ".join(text.split()))


def merged_day(pr: dict) -> date:
    return datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")).astimezone(KST).date()


def render(prs: list[dict], today: date, repo: str = DEFAULT_REPO) -> str:
    """영역 안에 들어갈 마크다운(표지 줄 제외)."""
    day = (today - START).days + 1
    since = today - timedelta(days=RECENT_DAYS - 1)
    recent = sorted(
        (p for p in prs if p.get("mergedAt") and since <= merged_day(p) <= today),
        key=lambda p: p["number"], reverse=True,
    )
    lines = [
        "## 진행 현황",
        "",
        f"{START.isoformat()}에 시작해 {today.isoformat()} 기준 {day}일째, 머지된 PR {len(prs)}개.",
        "",
        f"최근 {RECENT_DAYS}일({since.isoformat()} ~ {today.isoformat()}) 머지된 PR {len(recent)}개"
        + (":" if recent else "."),
    ]
    if recent:
        lines.append("")
        lines += [
            f"- [#{p['number']}](https://github.com/{repo}/pull/{p['number']}) {escape(p['title'])}"
            for p in recent[:RECENT_MAX]
        ]
        if len(recent) > RECENT_MAX:
            lines.append(f"- 그 밖에 {len(recent) - RECENT_MAX}개")
    lines.append("")
    lines.append("이 영역은 `harness/tools/update_readme_progress.py`가 매주 채운다(`.github/workflows/readme-weekly.yml`).")
    return "\n".join(lines)


def replace_block(text: str, body: str) -> str:
    start, end = text.find(BEGIN), text.find(END)
    if start < 0 or end < start:
        raise ValueError(f"README에 {BEGIN} ... {END} 영역이 없다")
    return text[: start + len(BEGIN)] + "\n" + body + "\n" + text[end:]


def update(readme: Path, prs: list[dict], today: date, repo: str = DEFAULT_REPO) -> bool:
    """바뀌었으면 쓰고 True, 그대로면 쓰지 않고 False."""
    old = readme.read_text(encoding="utf-8")
    new = replace_block(old, render(prs, today, repo))
    if new == old:
        return False
    readme.write_text(new, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="README 진행 현황 영역 채우기")
    ap.add_argument("--readme", type=Path, default=ROOT / "README.md")
    ap.add_argument("--today", type=date.fromisoformat, default=None, help="기준 날짜(기본: 한국 시간 오늘)")
    ap.add_argument("--prs-json", type=Path, default=None, help="gh 대신 읽을 PR 목록 JSON(number, title, mergedAt)")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPO)
    args = ap.parse_args(argv)
    today = args.today or datetime.now(KST).date()
    prs = json.loads(args.prs_json.read_text(encoding="utf-8")) if args.prs_json else fetch_prs(args.repo)
    changed = update(args.readme, prs, today, args.repo)
    print("README 진행 현황을 고쳤다" if changed else "README 진행 현황은 그대로다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
