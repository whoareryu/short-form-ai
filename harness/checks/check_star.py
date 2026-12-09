"""옵시디언 스타 토폴로지 검사: 모든 .md가 루트 AGENTS.md(허브) 하나에만 연결되는지 확인한다."""

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[2]).resolve()
HUB = ROOT / "AGENTS.md"  # 루트 CLAUDE.md는 이 파일의 심볼릭 링크
SKIP = {"node_modules", "venv"}
CODE = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.S)
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)[^)]*\)")
WIKI = re.compile(r"\[\[([^\]]+)\]\]")
# git이 무시하는 파일(실행 결과 보고서 등)은 문서 그래프에 넣지 않는다
IGNORED = {
    (ROOT / line).resolve()
    for line in subprocess.run(
        ["git", "ls-files", "--others", "--ignored", "--exclude-standard", "--", "*.md"],
        cwd=ROOT, capture_output=True, text=True,
    ).stdout.splitlines()
}


def included(path: Path) -> bool:
    parts = path.relative_to(ROOT).parts
    return not (
        any(p.startswith(".") or p in SKIP for p in parts)
        or (path.name == "AGENTS.md" and path.parent != ROOT)
        or path.resolve() in IGNORED
    )


errors = []
pages = sorted(p for p in ROOT.rglob("*.md") if included(p))
for page in pages:
    name = page.relative_to(ROOT)
    text = CODE.sub("", page.read_text(encoding="utf-8"))
    if WIKI.search(text):
        errors.append(f"{name}: 위키링크 사용")
    targets = [
        (page.parent / unquote(t.split("#")[0])).resolve()
        for t in LINK.findall(text)
        if not re.match(r"[a-z]+:|#", t)
    ]
    for t in targets:
        if not t.exists():
            errors.append(f"{name}: 깨진 링크 {t}")
    if page.resolve() == HUB:
        if len(targets) != len(set(targets)):
            errors.append(f"{name}: 중복 링크")
    elif targets != [HUB]:
        errors.append(f"{name}: 허브 링크 하나만 있어야 함 (현재 {len(targets)}개)")

print("\n".join(errors) if errors else f"스타 토폴로지 통과: 문서 {len(pages)}개")
sys.exit(bool(errors))
