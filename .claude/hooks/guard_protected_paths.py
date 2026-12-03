"""PreToolUse: 수정하면 안 되는 경로를 막는다(_template 원본, 이미 커밋된 마이그레이션)."""

import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parents[2])).resolve()
data = json.load(sys.stdin)
path = (data.get("tool_input") or {}).get("file_path") or ""
if not path:
    sys.exit(0)
target = Path(path).resolve()


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    sys.exit(0)


if root / "backend/apps/_template" in target.parents:
    deny("backend/apps/_template 원본은 수정하지 않는다. 새 BC는 복사해서 만든다(backend/apps/CLAUDE.md).")

versions = root / "backend/alembic/versions"
if target.parent == versions and target.suffix == ".py":
    # 커밋된 것만 막는다(staged만 된 새 리비전은 고칠 수 있다)
    rel = target.relative_to(root).as_posix()
    tracked = subprocess.run(["git", "cat-file", "-e", f"HEAD:{rel}"], cwd=root, capture_output=True)
    if tracked.returncode == 0:
        deny("이미 커밋된 마이그레이션은 고치지 않는다. 변경은 새 리비전으로 만든다.")
