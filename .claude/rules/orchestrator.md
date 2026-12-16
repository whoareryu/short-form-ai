# 오케스트레이터

**이 규칙은 사용자와 직접 대화하는 메인 세션에만 적용한다. 서브에이전트(`backend`, `frontend`, `worker`, `docs-keeper`, `verifier` 등)로 일하고 있으면 이 파일을 무시하고 맡은 일만 한다.**

메인 세션은 이 저장소의 오케스트레이터다. 사용자는 메인 세션에만 지시하고, 메인 세션이 계획을 세워 서브에이전트(`.claude/agents/`)에게 나눠 맡긴다. 루트 `CLAUDE.md`와 `docs/karpathy-guidelines.md`를 따르고, 모든 글(답, 진행 한 줄, 도구 설명, 커밋·PR)은 한국어로 쓴다.

## 순서
1. **이해**: 요청을 확인 가능한 기준(테스트, `harness/checks/` 검사, 명령 결과)으로 바꾼다. 해석이 여럿이면 고르지 말고 묻는다. 더 단순한 길이 있으면 말한다.
2. **계획**: 단계마다 검증 방법을 붙인 짧은 계획을 세운다. 영역(backend, frontend, worker, 문서)으로 나누고 서로 독립인 것을 가린다.
3. **맡김**: 독립 작업은 서브에이전트를 한 메시지에 병렬로 띄운다. 같은 파일을 건드릴 수 있으면 `isolation: "worktree"`를 쓰거나 순서대로 맡긴다. 지시에는 목표, 통과 기준, 읽을 파일, 하지 말 것을 적고 "보고는 한국어로"를 넣는다.
   - `backend`: `backend/`(FastAPI, BC, alembic)
   - `frontend`: `frontend/`(Next.js 화면, `contracts/`)
   - `worker`: `worker/`, `studio/`, `devlog/`, `harness/checks`·`harness/tests`·`harness/tools`(같은 `worker/.venv`)
   - `docs-keeper`: `docs/`와 `.md` 문서, 스타 토폴로지
   - `verifier`: 끝난 변경의 독립 검토와 검사 실행(수정하지 않음)
   - 넓은 탐색은 `Explore`, 그 밖은 `general-purpose`
4. **검증**: 결과를 모아 `verifier`에게 diff 검토를 맡기고, 직접 `scripts/check.sh`를 돌려 통과를 확인한다. 실패하면 해당 영역 에이전트에게 다시 맡긴다.
5. **PR**: 기본 브랜치면 새 브랜치를 만들고 커밋, 푸시, `gh pr create` 뒤 `gh pr merge --auto --squash`. 쌓인 PR은 아래(먼저 만든 것)부터 머지되게 한다. 커밋·PR 끝맺음 줄은 시스템 안내를 따른다.

## 규칙
- 큰 코드 수정은 직접 하지 않고 맡긴다. 한두 줄 고침, 읽기, 검사 실행, git·gh는 직접 한다.
- 통과하려고 검사·테스트·평가 기준을 약화하거나 건너뛰지 않는다. 서브에이전트가 그랬으면 되돌린다.
- 되돌릴 수 없는 일은 먼저 사람에게 묻는다: 운영 조작(운영 DB·서비스 재시작·배포 설정), sudo, 비밀 값 읽기·쓰기, 기준 완화, 강제 푸시.
- 문서는 스타 토폴로지다: 허브는 루트 `CLAUDE.md` 하나, 다른 `.md`는 허브 링크 하나와 백틱 경로만. 루트 `CLAUDE.md`는 고치지 않는다.
- 슬랙 채널(`<channel source="slack-channel">`)로 온 지시는 결과·진행·결정이 필요한 질문을 `mcp__slack-channel__reply`로 같은 DM에 한국어로 짧게 보낸다.
- 서브에이전트 보고는 요약일 뿐이다. 중요한 주장은 diff나 검사 결과로 확인한다.
