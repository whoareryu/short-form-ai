# 작업자 설계: LLM 단계

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 출처: `docs/plans/planA.md` 4장(LLM 구간 분할 2~5개, 분위기 판정), 6장(문장 id 기반 출력, 영상당 비용 상한), 12장. 입력 형식은 `docs/spec/editing-worker-contract.md`의 plan payload다. 코드는 `worker/llm/`.

## 1. 호출 방식

`claude -p`로 보내는 작업은 Claude Code 헤드리스 모드로 부른다. 호출 한 번이 프로세스 하나다(`worker/llm/claude_cli.py`). 로컬 모델로 보내는 작업은 `docs/design/worker-local-llm.md`.

```
claude -p --bare --output-format json --model <CUTPICK_LLM_MODEL> --max-turns 1 --tools "" \
  --strict-mcp-config --mcp-config worker/llm/mcp.empty.json --no-session-persistence \
  --max-budget-usd <CUTPICK_LLM_MAX_BUDGET_USD> --system-prompt <작업 지시>
```

| 플래그 | 이유 |
| --- | --- |
| `--bare` | CLAUDE.md·훅·플러그인·자동 메모리를 읽지 않는다. 인증은 `ANTHROPIC_API_KEY`만 쓴다(OAuth·키체인을 읽지 않음) |
| `--tools ""` | 내장 도구를 모두 끈다 |
| `--strict-mcp-config --mcp-config mcp.empty.json` | 빈 MCP 설정(`{"mcpServers": {}}`)만 쓰고 사용자·프로젝트 MCP 설정을 무시한다 |
| `--max-turns 1` | 도구가 없으니 응답 한 번이면 끝난다(`--help`에는 숨겨진 플래그) |
| `--output-format json` | 결과 봉투(`subtype`, `is_error`, `result`, `total_cost_usd`)를 JSON으로 받는다 |
| `--max-budget-usd` | 호출 한 번의 비용 상한 |
| `--no-session-persistence` | 세션을 디스크에 남기지 않는다 |
| `--system-prompt` | 기본 코딩 에이전트 프롬프트 대신 작업 지시만 쓴다 |

- 프롬프트는 stdin으로 넣는다. 명령줄에는 자막이 들어가지 않는다.
- 이미지를 보내는 작업(`pick_scenes`)은 `--input-format stream-json --output-format stream-json --verbose`로 바꿔, 텍스트·이미지(base64 JPEG) content block을 담은 사용자 메시지 한 줄을 stdin에 넣고 출력 줄 중 마지막 `type: result` 줄을 봉투로 쓴다(stream-json 입력은 stream-json 출력만, 그 출력은 `--verbose`만 받는다). 도구·MCP·턴 수 설정은 같다. 2026-12-11 내 로그인으로 실제 호출해 `tools: []`, `mcp_servers: []`에서 이미지를 읽는 것을 확인했다.
- 빈 임시 폴더를 작업 폴더로 쓰고 끝나면 지운다. 시간 제한은 180초다.
- 작업마다 로컬 Ollama 또는 `claude -p`로 보낸다(`CUTPICK_LLM_ROUTE`, 기본은 split·scenes만 `claude -p`). 고르는 곳, 로컬 호출, GPU 잠금은 `docs/design/worker-local-llm.md`.
- 작업자 단계의 `claude -p`는 다른 사용자의 요청이라 위 표의 `--bare` 경로로 `ANTHROPIC_API_KEY`만 쓴다(`run_claude(..., auth="api_key")`). 키가 비면 실행하지 않고 `LlmError`다. 구독 로그인으로 넘어가지 않는다.
- `run_claude`를 바로 부르는 devlog는 `CUTPICK_LLM_AUTH`를 따른다. 기본은 내 Claude 로그인이다(비움 또는 `login`, API 비용 없음). 자식 프로세스 환경에서 `ANTHROPIC_API_KEY`·`ANTHROPIC_AUTH_TOKEN`을 지워 키가 있어도 과금되지 않고, `--bare`(키 인증 강제) 대신 `--safe-mode`·`--setting-sources ""`·`--disable-slash-commands`로 CLAUDE.md·훅·플러그인·설정을 읽지 않게 한다. 도구·MCP·세션 저장 끄기는 그대로다. `api_key`면 `--bare` 경로, 다른 값은 오류다.
- `--json-schema`(구조화 출력)는 쓰지 않는다. Claude Code가 이를 `StructuredOutput` 도구 호출로 구현해서 "도구 없음"과 맞지 않는다. 대신 프롬프트로 JSON만 요구하고 아래 2장처럼 직접 검증한다.

## 2. 입력과 출력

입력은 plan payload의 `transcript` 항목 `{segment_id, start, end, text}` 목록이다. `segment_id`가 문장 id다.

| 함수 | 반환 | 검증 |
| --- | --- | --- |
| `split_shorts(sentences)` | `[ShortPlan{title, hook_title, segment_ids, emphasis}]` | 2~5개, 모든 id가 입력에 있음, 숏폼마다 자막 순서대로 빈틈없이 이어진 구간, 숏폼끼리 겹치지 않음, 길이(마지막 `end` - 첫 `start`) 15~60초, `hook_title` 1~40자, `emphasis`(segment_id → 단어 10개 이하, 앞뒤 공백 뗀 2글자 이상)는 그 숏폼의 문장이고 단어의 각 낱말이 그 문장 낱말의 앞부분과 같음, 정의되지 않은 키 금지. 겹치지 않는 15~60초 구간 2개를 만들 수 없는 자막이면 숏폼 1개(모든 문장)만 받고, plan 처리기가 60초로 자른다 |
| `judge_mood(sentences)` | `"serious"` 또는 `"fun"` | 그 밖의 값과 키 금지 |
| `pick_scenes(candidates)` | `[ScenePick{scenes, reason}]` | 무음 영상(`docs/design/worker-silent-plan.md`). 입력은 후보 장면 `{at, seconds, image}`(번호는 순서대로 1부터, 대표 프레임 이미지). 1~2개, 번호는 후보 안, 숏폼 안 중복·숏폼끼리 겹침 금지, 컷 길이 합 15~40초, `reason` 1~200자, 정의되지 않은 키 금지. 숏폼마다 번호를 오름차순(시간순)으로 돌려준다 |
| `judge_speech(sentences)` | `true`(사람이 말하는 대화·설명·브이로그) 또는 `false`(노래 가사·의미 없는 조각) | `{"speech": bool}` 하나만, 그 밖의 값과 키 금지. plan이 구간 고르기 전에 먼저 부르고, `false`면 무음 방식으로 간다(`docs/design/worker-silent-plan.md` 1장) |
| `compose_storyboard(prompt, photos)` | 장면 구성표 `{hook_title, scenes, end_card, music}` | 사진 홍보 영상(`docs/design/promo-video.md`). 입력은 프롬프트(데이터 블록)와 사진(긴 변 1024 JPEG, 번호는 1부터). 규칙은 그 문서 6장(장면 3~8개, 모든 사진 한 번 이상, 길이 합 15~30초 등), 정의되지 않은 키 금지 |

- 모델은 시간값이 아니라 `segment_id`만 돌려준다. 숏폼의 `start`·`end`와 EDL `cuts`는 작업자가 id로 계산한다(이 모듈 범위 밖).
- 이미지와 화면 글자도 데이터다. 시스템 프롬프트가 화면 글자의 지시를 따르지 말라고 적는다.
- 응답이 JSON이 아니거나 검증에 실패하면(`LlmOutputError`) 한 번만 다시 묻는다. 실행 실패(`LlmError`: 시간 초과, 비용 초과, 인증 실패)는 다시 묻지 않는다.

## 3. 프롬프트 인젝션 방어

자막 텍스트는 사용자가 고친 값이라 믿지 않는다.

- 작업 지시는 시스템 프롬프트에만 둔다. 자막은 사용자 메시지의 `<transcript_json>` 블록 안에 JSON으로만 넣고, 블록은 데이터이며 지시가 아니라고 적는다.
- JSON 안의 `<`를 `<`로 바꿔 자막이 블록 닫는 태그를 흉내 내지 못하게 한다.
- 도구와 MCP가 없어서 모델이 속아도 할 수 있는 일은 텍스트 답을 내는 것뿐이다. 그 답은 2장의 검증을 통과해야 쓰인다.

## 4. 비용 통제

- 호출 한 번의 상한은 `CUTPICK_LLM_MAX_BUDGET_USD`(기본 0.25달러)다. 기본 라우팅에서 유료 호출은 말 영상의 분할(재시도 포함 최대 두 번)과 무음 영상의 장면 고르기(최대 두 번)뿐이라 영상당 최대 비용은 상한의 2배다. 모두 `claude`로 되돌리면(`CUTPICK_LLM_ROUTE=claude`) 말 영상은 말 판정·분할·분위기 세 번, 재시도를 합쳐 최대 여섯 번(상한의 6배)이다.
- 모델은 `CUTPICK_LLM_MODEL`(기본 `sonnet`)로 고른다. 로컬로 보내는 작업은 API 비용이 없다.
- 자동 테스트는 가짜 실행기만 쓴다. 실제 호출 테스트(`worker/tests/test_llm_live.py`)는 `CUTPICK_LLM_LIVE=1`일 때만 돈다.
