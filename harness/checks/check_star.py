"""옵시디언 스타 토폴로지 검사: 저장소 루트를 볼트로 열었을 때 그래프가 허브 하나짜리 별 모양인지 확인한다.

옵시디언이 그래프에 그리는 노드를 그대로 계산한다.
- 점으로 시작하는 폴더·파일은 볼트에 없다.
- `.obsidian/app.json`의 `userIgnoreFilters`(제외 파일)에 걸린 파일은 그래프에 없다.
  필터는 경로 앞부분 일치, `/.../`로 감싼 것은 정규식이다.
- 볼트 안을 가리키는 심볼릭 링크는 옵시디언이 무시하거나(폴더) 지원하지 않는다(파일).
  어느 쪽이든 결과가 같도록 `.md` 심볼릭 링크는 모두 제외 필터에 있어야 한다.
- 링크는 심볼릭 링크를 따라가지 않고 경로 그대로 풀어 노드에 붙인다.

통과 조건: 허브(루트 CLAUDE.md, 실제 파일) 노드 1개, 나머지 노드는 허브 링크 하나만, 고아·중복 노드 없음.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[2]).resolve()
HUB = "CLAUDE.md"  # 루트 AGENTS.md는 이 파일의 심볼릭 링크
CODE = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.S)
FRONT = re.compile(r"\A---\n.*?\n---\n", re.S)
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)[^)]*\)")
REF = re.compile(r"^ {0,3}\[[^\]\n]+\]:\s*(\S+)", re.M)  # 참조형 링크 정의
WIKI = re.compile(r"\[\[([^\]]+)\]\]")
# 옵시디언 태그: 글자·숫자·_·-·/ 로 이뤄지고 숫자만은 아니다(#38은 태그가 아니고 #54가는 태그다)
TAG = re.compile(r"(?:^|\s)#[\w/-]*[^\W\d][\w/-]*")
# 제외 필터로 숨겨도 되는 실제 파일(루트 CLAUDE.md 규칙의 예외: 자동 생성 문서)
ALLOWED_HIDDEN = {"frontend/AGENTS.md"}


def ignore_filters() -> list[str]:
    app = ROOT / ".obsidian" / "app.json"
    return json.loads(app.read_text(encoding="utf-8")).get("userIgnoreFilters", []) if app.exists() else []


def excluded(rel: str, filters: list[str]) -> bool:
    for f in filters:
        if len(f) > 1 and f.startswith("/") and f.endswith("/"):
            if re.search(f[1:-1], rel):
                return True
        elif rel.startswith(f):
            return True
    return False


def vault_md() -> list[str]:
    """볼트에 보이는 .md 경로(점 폴더 제외, 폴더 심볼릭 링크는 따라가지 않는다)."""
    found = []
    filters = ignore_filters()
    for dirpath, dirnames, filenames in os.walk(ROOT):
        base = Path(dirpath).relative_to(ROOT).as_posix()
        prefix = "" if base == "." else base + "/"
        # 숨김 폴더와 제외 필터에 걸린 폴더(node_modules 등)는 들어가지 않는다
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and not excluded(prefix + d + "/", filters))
        for name in filenames:
            if name.endswith(".md") and not name.startswith("."):
                found.append((Path(dirpath) / name).relative_to(ROOT).as_posix())
    return sorted(found)


def git_ignored() -> set[str]:
    out = subprocess.run(
        ["git", "ls-files", "--others", "--ignored", "--exclude-standard", "--", "*.md"],
        cwd=ROOT, capture_output=True, text=True,
    ).stdout
    return set(out.splitlines())


def link_targets(rel: str, text: str) -> list[str]:
    """링크 대상을 볼트 기준 경로로 푼다. 바깥 주소·같은 문서 안 앵커는 뺀다."""
    raw = LINK.findall(text) + REF.findall(text)
    base = os.path.dirname(rel)
    return [
        os.path.normpath(os.path.join(base, unquote(t.strip("<>").split("#")[0]))).replace(os.sep, "/")
        for t in raw
        if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|#", t)
    ]


def main() -> int:
    filters = ignore_filters()
    ignored = git_ignored()
    errors = []
    nodes = []
    for rel in vault_md():
        path = ROOT / rel
        hidden = excluded(rel, filters)
        if path.is_symlink() and not hidden:
            errors.append(f"{rel}: 심볼릭 링크 문서가 옵시디언 제외 필터(userIgnoreFilters)에 없음")
        elif rel in ignored and not hidden:
            errors.append(f"{rel}: git 무시 파일이 옵시디언 제외 필터(userIgnoreFilters)에 없음")
        elif hidden and not path.is_symlink() and rel not in ignored and rel not in ALLOWED_HIDDEN:
            errors.append(f"{rel}: 실제 문서를 옵시디언 제외 필터로 숨김(검사를 피할 수 없다)")
        elif not hidden:
            nodes.append(rel)

    # 걸어 들어가지 않은 제외 폴더 안의 실제 문서도 숨길 수 없다
    tracked = subprocess.run(["git", "ls-files", "--", "*.md"], cwd=ROOT, capture_output=True, text=True).stdout
    for rel in tracked.splitlines():
        path = ROOT / rel
        seen = rel in nodes or any(e.startswith(f"{rel}:") for e in errors)
        if not seen and excluded(rel, filters) and not path.is_symlink() and rel not in ALLOWED_HIDDEN \
                and not any(p.startswith(".") for p in Path(rel).parts):
            errors.append(f"{rel}: 실제 문서를 옵시디언 제외 필터로 숨김(검사를 피할 수 없다)")

    if HUB not in nodes:
        errors.append(f"{HUB}: 허브가 그래프 노드가 아님(실제 파일이어야 하고 제외 필터에 없어야 함)")

    for rel in nodes:
        text = (ROOT / rel).read_text(encoding="utf-8")
        if FRONT.match(text):
            errors.append(f"{rel}: 앞부분 속성(frontmatter) 사용")
        text = CODE.sub("", FRONT.sub("", text))
        if WIKI.search(text):
            errors.append(f"{rel}: 위키링크 사용")
        if tag := TAG.search(text):
            errors.append(f"{rel}: 태그 사용 {tag.group().strip()}")
        targets = link_targets(rel, text)
        for t in targets:
            if not (ROOT / t).exists():
                errors.append(f"{rel}: 깨진 링크 {t}")
        if rel == HUB:
            if len(targets) != len(set(targets)):
                errors.append(f"{rel}: 중복 링크")
        elif targets != [HUB]:
            errors.append(f"{rel}: 허브 링크 하나만 있어야 함 (현재 {targets})")

    print("\n".join(errors) if errors else f"스타 토폴로지 통과: 옵시디언 노드 {len(nodes)}개(허브 1 + 문서 {len(nodes) - 1})")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
