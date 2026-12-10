"""PreToolUse: 사용자 화면에 보이는 도구 설명(description)에 한글이 없으면 막는다(루트 CLAUDE.md "안내는 한국어로")."""

import json
import re
import sys

data = json.load(sys.stdin)
desc = (data.get("tool_input") or {}).get("description")
if isinstance(desc, str) and desc.strip() and not re.search(r"[가-힣]", desc):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"도구 설명은 한국어로 쓴다(루트 CLAUDE.md 규칙). 받은 설명: {desc!r}. 한국어로 바꿔 다시 부른다."}},
        ensure_ascii=False))
