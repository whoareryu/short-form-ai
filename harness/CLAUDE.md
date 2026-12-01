# harness

허브: [루트 CLAUDE.md](../CLAUDE.md)

에이전트가 안전하게 일하고 스스로 결과를 확인하게 하는 장치를 둔다.

- `guardrails/`: 금지 동작을 막는 코드. Claude Code 권한은 `.claude/settings.json`에 둔다.
- `checks/`: 자동 검증. 사람이 읽지 않아도 통과와 실패가 갈려야 한다.
- `tools/`: 에이전트가 호출하는 도구.

규칙

- 같은 실수가 반복되면 문장 지시를 늘리지 말고 `checks/`의 검사로 막는다.
- 검사를 추가할 때는 위반 사례에서 실제로 실패하는지 확인한다.
