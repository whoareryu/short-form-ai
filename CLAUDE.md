# CutPick 작업 안내

긴 영상에서 숏폼을 골라 편집해 주는 서비스다. 이 파일은 5분 안에 읽는 입구다. 깊은 내용은 아래 `docs/` 링크로 들어간다. 루트 `AGENTS.md`는 이 파일을 가리키는 심볼릭 링크다.

## 일하는 방식
원문은 `docs/karpathy-guidelines.md`에 있다.

1. **먼저 생각한다.** 가정을 밝히고, 해석이 여럿이면 고르지 말고 묻는다. 더 단순한 길이 있으면 말한다.
2. **단순하게.** 요청한 것만 최소 코드로 만든다. 쓰지 않을 추상화·설정·오류 처리를 넣지 않는다.
3. **필요한 곳만 고친다.** 주변 코드를 "개선"하지 않고 기존 스타일을 따른다. 내 변경이 만든 찌꺼기만 지운다.
4. **목표로 검증한다.** 작업을 확인 가능한 기준(테스트, 검사)으로 바꾸고 통과할 때까지 반복한다.

## 구조 한눈에
- `frontend/`(Next.js, Vercel) → `backend/`(FastAPI, 온프레미스 WSL PC, Cloudflare Tunnel) ← `worker/`(GPU 작업자, HTTP 폴링)
- 큐는 Postgres `editing_jobs` 테이블, 미디어는 R2 presigned URL로 주고받는다.
- 전체 그림, 배포, 상태 흐름, 계층 규칙은 [ARCHITECTURE](docs/ARCHITECTURE.md)에 있다.

## 폴더 지도
작업할 폴더의 문서를 먼저 읽는다. 폴더 문서에는 그 코드 영역의 로컬 제약만 짧게 적는다.

| 문서 | 역할 |
| --- | --- |
| [backend](backend/CLAUDE.md) | 서버 |
| [backend/core](backend/core/CLAUDE.md) | 전역 인프라 |
| [backend/apps](backend/apps/CLAUDE.md) | BC 모음과 `_template` |
| [backend/tests](backend/tests/CLAUDE.md) | 서버 테스트 |
| [frontend](frontend/CLAUDE.md) | 화면 |
| [worker](worker/CLAUDE.md) | GPU 작업자 |
| [studio](studio/CLAUDE.md) | 커머스 숏폼 생산(트렌드 → 기획 → 변형) |
| [devlog](devlog/CLAUDE.md) | 개발 일지·홍보 릴스 생성과 인스타 게시·인사이트 보고 |
| [harness](harness/CLAUDE.md) | 에이전트 가드레일·검사·도구 |
| [loop](loop/CLAUDE.md) | 실험 루프 |
| [docs](docs/CLAUDE.md) | 정의·설계·스펙·계획·검증 기록 |

## 깊은 문서
| 문서 | 내용 |
| --- | --- |
| [기획](docs/plans/planA.md) | 서비스 기획과 단계 |
| [작업자 계약](docs/spec/editing-worker-contract.md) | 백엔드 ↔ 작업자 HTTP 계약 |
| [백엔드 설계](docs/design/backend-editing.md) | `editing` BC 설계 |
| [화면 설계](docs/design/frontend-screens.md) | 화면 흐름 |
| [작업자 LLM](docs/design/worker-llm.md) | `claude -p` 헤드리스 단계 |
| [코드 리뷰 기록](docs/review-verification/backend-code-review.md) | 백엔드 리뷰와 검증 |
| [Karpathy 지침](docs/karpathy-guidelines.md) | 일하는 방식 원문 |

## 명령
- `scripts/setup.sh`: 처음 설치, `scripts/dev.sh`: 로컬 실행
- `scripts/check.sh`: 작업을 마치기 전에 반드시 실행한다(문서 그래프, 백엔드·작업자 테스트, 프론트 타입).
- `.claude/`는 Claude Code 설정(`agents/`, `skills/`, `hooks/`, `rules/`), 도구에 묶이지 않는 검사와 도구는 `harness/`에 둔다. 공용 스크립트는 `scripts/`, 서버 전용은 `backend/scripts/`.

## 규칙
- **안내는 한국어로**: 사용자 화면에 보이는 글은 모두 한국어로 쓴다. 답변·질문·요약·커밋 메시지뿐 아니라 도구 호출 사이의 짧은 진행 한 줄, 도구 호출의 설명(`description`), 생각 글도 포함한다. 영어로 쓰지 않는다(도구 설명은 `.claude/hooks/guard_korean_description.py`, 답변과 진행 한 줄은 `.claude/hooks/guard_korean_reply.py`가 검사한다). 코드·명령·파일 경로·식별자만 원래 표기를 둔다. 서브에이전트에게도 보고를 한국어로 하라고 지시한다.
- 통과하려고 검사, 테스트, 평가 기준을 약화하거나 건너뛰지 않는다. 검사가 틀렸다면 고치기 전에 사람에게 알린다.
- **문서 링크(스타)**: 이 파일이 유일한 허브다. 나머지 `.md`는 첫 제목 바로 아래에 허브 링크(`CLAUDE.md` 경로) 하나만 두고, 다른 문서는 백틱 경로로만 쓴다. 위키링크, 태그, 경로 import, 이미지는 쓰지 않는다. 외부 패키지 문서, 자동 생성 `frontend/AGENTS.md`, `.claude/` 안 문서는 예외다.
- 폴더 문서의 실제 파일은 `docs/<이름>-CLAUDE.md`(깊이 2는 `docs/backend/`)에 두고 폴더에는 심볼릭 링크를 둔다.
- 새 `.md`를 추가해도 이 파일은 고치지 않는다. 이 파일은 입구로 남도록 짧게 유지한다.
