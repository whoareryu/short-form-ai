"""PostToolUse: 편집한 파일 종류에 맞는 빠른 검사를 돌린다. 실패하면 exit 2로 Claude에게 알린다."""

import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parents[2])).resolve()
data = json.load(sys.stdin)
path = (data.get("tool_input") or {}).get("file_path") or (data.get("tool_response") or {}).get("filePath") or ""
if not path:
    sys.exit(0)
target = Path(path).resolve()

checks = []
backend = root / "backend"
if target.suffix == ".py" and backend in target.parents and (backend / ".venv/bin/python").exists():
    checks.append(("의존 방향 검사", [str(backend / ".venv/bin/python"), "-m", "pytest", "-q", "tests/architecture"], backend))
if target.suffix == ".md":
    checks.append(("문서 링크 검사", [sys.executable, "harness/checks/check_star.py"], root))

for name, cmd, cwd in checks:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"{name} 실패 ({target.name} 수정 후):\n{(result.stdout + result.stderr)[-3000:]}", file=sys.stderr)
        sys.exit(2)
