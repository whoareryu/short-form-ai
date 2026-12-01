> 출처: Andrej Karpathy의 관찰에서 파생된 제3자 정리, MIT — https://github.com/forrestchang/andrej-karpathy-skills

# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

---

## 폴더 지도

여기부터는 원문이 아니라 이 템플릿의 규칙이다. 작업할 폴더의 문서를 먼저 읽는다.

| 문서 | 역할 |
| --- | --- |
| [backend](backend/CLAUDE.md) | 서버. 의존 방향 규칙 |
| [backend/core](backend/core/CLAUDE.md) | 전역 인프라 |
| [backend/apps](backend/apps/CLAUDE.md) | BC 모음과 `_template` |
| [backend/tests](backend/tests/CLAUDE.md) | 서버 테스트 |
| [frontend](frontend/CLAUDE.md) | 화면 |
| [harness](harness/CLAUDE.md) | 에이전트 가드레일·검사·도구 |
| [loop](loop/CLAUDE.md) | 실험 루프 |
| [knowledge](knowledge/CLAUDE.md) | 원본과 정리 위키 |
| [docs](docs/CLAUDE.md) | 정의·설계·스펙·계획·검증 기록 |

`.claude/`는 Claude Code가 직접 읽는 설정이다: `agents/`(서브에이전트), `skills/`(작업 절차), `hooks/`(자동 실행 스크립트), `rules/`(경로별 규칙). 도구에 묶이지 않는 검사와 도구는 `harness/`에 둔다.

작업을 마치기 전에 `scripts/check.sh`를 실행한다(문서 그래프, 백엔드 테스트, 프론트엔드 타입). 저장소 공용 스크립트는 `scripts/`, 서버 전용 스크립트는 `backend/scripts/`에 둔다.

## 검사 규칙

통과하려고 검사, 테스트, 평가 기준을 약화하거나 건너뛰지 않는다. 검사가 틀렸다면 고치기 전에 사람에게 알린다.

## 문서 링크 규칙 (스타)

- 이 파일이 유일한 허브다. 위 표의 링크는 문서마다 정확히 하나다.
- `knowledge/raw/`의 원본, 외부 패키지 문서, 자동 생성되는 `AGENTS.md`는 예외다(그래프 필터로 숨긴다). `.claude/` 안의 문서도 예외다(옵시디언이 점 폴더를 표시하지 않는다). 나머지 모든 `.md`는 첫 제목 바로 아래에 이 허브로 가는 상대 마크다운 링크를 하나만 둔다.
- 새 `.md`를 추가해도 이 파일은 고치지 않는다.
- 그 외의 문서 간 참조는 백틱 경로로만 쓴다. 위키링크, 태그, 경로 import, 이미지는 쓰지 않는다.
