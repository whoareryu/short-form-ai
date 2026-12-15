# 작업자 설계: 작업별 LLM 혼합 (승인됨, 2026-12-15, PR #31)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 출처: `docs/plans/ops-readiness-2026-12.md` P0(작업자가 개인 Claude 구독 로그인으로 다른 사용자 요청을 처리), 사용자 결정(2026-12-15: 혼합, 검열 해제 모델 쓰지 않음). 측정 기록은 `docs/review-verification/worker-local-llm.md`. 지금 `claude -p` 호출 방식은 `docs/design/worker-llm.md`, GPU 잠금은 `docs/design/worker-runner.md` 3장.

## 1. 목표와 범위

- 작업자가 다른 사용자의 요청을 내 Claude 구독 로그인으로 처리하지 않게 한다. 작업마다 이 PC GPU의 로컬 모델(Ollama) 또는 Anthropic API 키(`claude -p --bare`) 중 하나로 보낸다.
- 대상은 작업자 단계 전부다(`worker/llm/tasks.py`의 `_ask`를 지나는 호출: 말 판정·분할·분위기·장면 고르기·스티커·홍보 장면 구성표). devlog는 이번에 바꾸지 않는다(6장 열린 질문).
- 프롬프트, 검증(`tasks.py`, `compose.py`), 재시도 규칙(형식 오류만 한 번 다시)은 그대로다. 로컬 모델 답도 같은 검증을 통과해야 쓰인다.
- 검열 해제판(abliterated, heretic)은 쓰지 않는다. 우리 단계는 JSON만 주고받아 이점이 없고, 자막 속 지시에 더 잘 넘어갈 수 있다.

## 2. 작업별 기본 백엔드

측정(`docs/review-verification/worker-local-llm.md`)과 사용자 결정으로 정한다.

| 작업 | 이름 | 기본 | 근거 |
| --- | --- | --- | --- |
| 말 판정 | `speech` | local | Qwen3.5-9B 15/15, 호출 중앙 9.9초 |
| 분위기 판정 | `mood` | local | 15/15, 9.7초 |
| 홍보 장면 구성표(이미지) | `compose` | local | 5/5, 12.2초 |
| 스티커 고르기 | `stickers` | local | 쉬운 작업이고 실패해도 스티커 없이 계속한다(재지 않음) |
| 숏폼 나누기 | `split` | claude | 9B 2/15, 27B도 7/15라 쓸 수 없다 |
| 무음 장면 고르기(이미지 여러 장) | `scenes` | claude | 재지 않았다. 길이 합 규칙이 split과 비슷하게 어렵고 이미지가 많아 문맥이 크다. 재고 나서 옮긴다(6장) |

- 로컬 모델은 `qwen3.5:9b`다. GPU 최대 8.8GB라 16GB 카드에 여유가 있다. 27B Q3는 split 말고는 9B보다 나을 것이 없고 2.5배 느리며 15.9GB를 쓴다. Gemma 4 26B Q3는 16.0GB에서 시간 초과가 났다.

## 3. 설정과 호출

### 3.1 라우팅: `CUTPICK_LLM_ROUTE`

- 비우면 2장 기본값이다. 쉼표로 나눈 항목이고, `local`·`claude` 하나만 쓰면 모든 작업, `작업=백엔드`는 그 작업만 바꾼다. 뒤 항목이 앞 항목을 덮는다.
  - `split=local`: split 보정 실험이 통과하면 분할도 로컬로(변수 하나)
  - `claude`: 모두 API 키로(Ollama가 멈췄을 때 되돌리기)
  - `local,split=claude`: 장면 고르기까지 로컬로
- 모르는 작업 이름이나 백엔드는 짐작하지 않고 `LlmError`다(처리기가 `Retryable`로 바꾼다).
- 더 단순한 길과 비교: 작업마다 변수 하나씩(`CUTPICK_LLM_SPLIT_BACKEND` …)은 여섯 개가 되고, "전부 되돌리기"가 변수 여섯 번이다. 백엔드 하나만 고르는 변수(`CUTPICK_LLM_BACKEND`)로는 혼합을 표현할 수 없다. 그래서 변수 하나에 기본값 표를 코드에 두었다.
- 고르는 곳은 `tasks._ask` 한 곳이다. 모든 작업자 단계가 지나고(`compose.py`도 `_ask`를 쓴다) devlog는 지나지 않는다.

### 3.2 claude: API 키로만

- 작업자 단계의 claude는 `run_claude(..., auth="api_key")`로 부른다. `CUTPICK_LLM_AUTH`를 보지 않는다.
- `ANTHROPIC_API_KEY`가 비면 `claude -p`를 실행하지 않고 `LlmError("ANTHROPIC_API_KEY가 없어 …")`다. 구독 로그인으로 떨어지지 않는다(추천안을 채택). 떨어지게 하면 키를 깜빡했을 때 약관 문제가 조용히 되살아나고, 실패는 작업 실패와 작업자 로그에 바로 보인다.
- 키는 사람이 `worker/.env`에 넣는다. 모델·비용 상한(`CUTPICK_LLM_MODEL`, `CUTPICK_LLM_MAX_BUDGET_USD`)은 그대로다.
- `CUTPICK_LLM_AUTH`(기본 `login`)는 `run_claude`를 바로 부르는 devlog만 쓴다.

### 3.3 local: Ollama

`worker/llm/local.py`의 `run_local`이 `POST {CUTPICK_LLM_LOCAL_URL}/api/chat`(기본 `http://127.0.0.1:11434`)을 한 번 부른다. 새 의존성 없이 `httpx`를 쓴다.

| 필드 | 값 | 이유 |
| --- | --- | --- |
| `model` | `CUTPICK_LLM_LOCAL_MODEL`(기본 `qwen3.5:9b`) | 2장 |
| `messages` | 시스템 프롬프트, 사용자 메시지 | content block 목록이면 텍스트는 줄바꿈으로 잇고 이미지 base64는 `images`로 |
| `format` | `"json"` | JSON만 내게 한다 |
| `think` | `false` | 생각 글을 끄고 시간을 줄인다 |
| `stream` | `false` | 답 하나로 받는다 |
| `options` | `temperature 0.2`, `num_ctx 16384` | 측정 조건과 같다 |
| `keep_alive` | `0` | 답한 뒤 바로 GPU에서 내린다(4장) |

- `tools`는 넣지 않는다. 도구가 없어 모델이 속아도 할 수 있는 일은 텍스트 답뿐이다.
- 시간 제한은 `claude -p`와 같은 180초다.
- 연결 실패·시간 초과·HTTP 오류·봉투가 JSON 아님은 `LlmError`(다시 묻지 않음, 처리기가 `Retryable`로), 모델 답이 JSON이 아니면 `LlmOutputError`(한 번 다시 묻는다).
- 비용 상한은 로컬에 해당하지 않는다.

## 4. GPU 공유

- 작업자는 작업 하나를 처리하는 동안 GPU 잠금(`/tmp/cutpick-gpu.lock`)을 잡는다(`runner/loop.py`의 `_process`).
- `run_local`은 항상 `gpu_lock()` 안에서 부른다. 그래서 `gpu_lock`을 같은 스레드에서 다시 잡을 수 있게(재진입) 바꿨다. 이미 잡은 경로면 파일을 새로 열지 않고 지나가고, 가장 바깥 with가 끝날 때 놓는다. 다른 스레드·프로세스는 지금처럼 기다린다.
- 작업자 안에서는 이미 잡은 잠금이라 바로 지나가고, 나중에 devlog가 로컬을 쓰게 되면 작업자가 놓을 때까지 기다린다.
- `keep_alive: 0`이라 잠금을 놓을 때 모델도 GPU에서 내려가 있다. 다음 GPU 단계(render, devlog 사진 생성)가 메모리를 다 쓸 수 있다. 값은 호출마다 모델 올리기(9B 중앙 약 5.3초)다. 말 영상 하나에 로컬 호출은 말 판정·분위기 두 번이라 10초 남짓이다.
- 첫 호출은 디스크에서 읽어 더 느리다(측정 첫 호출 120초, 그중 올리기 61초). 180초 안이지만 디스크 캐시가 비면 다시 생길 수 있다.

## 5. 배포

- Ollama는 sudo 없이 `~/.local/ollama`에 풀어 두었다(`~/.local/ollama/bin/ollama`). 모델은 사용자 홈 `~/.ollama`에 있고 `qwen3.5:9b`는 이미 받아 두었다.
- 상시 실행은 `worker/deploy/cutpick-ollama.service`(사람이 설치). `OLLAMA_HOST=127.0.0.1:11434`로 이 PC 안에서만 연다. 작업자 단위가 `After`·`Wants`로 기다리게 하지는 않는다. Ollama가 없으면 로컬 작업이 `Retryable`로 실패하고 `CUTPICK_LLM_ROUTE=claude`로 되돌릴 수 있다.
- 순서: API 키 넣기 → Ollama 단위 설치·시작 → 작업자 코드 배포·재시작. 거꾸로 하면 그 사이 작업이 실패해 다시 시도된다.

## 6. 열린 질문

1. **devlog는 어떤 백엔드를 쓸까.** devlog(`devlog/script.py`·`beforeafter.py`·`promoreel.py`)는 내 계정 콘텐츠를 만드는 내 사용이라 다른 사용자의 요청을 대신 보내는 경우가 아니다. 추천: 지금처럼 구독 로그인(`claude -p`) 유지. 대본·문구는 품질이 중요하고 비용이 없으며, 로컬로 바꾸면 사용자 작업과 GPU를 나눠 써 기다리게 된다. 다만 사람 확인 없이 자동으로 도는 경로라 약관 해석은 사람이 확인한다. 바꾸게 되면 `run_local`이 이미 GPU 잠금을 잡으므로 호출 한 곳만 바꾸면 된다. 이번 구현은 devlog를 건드리지 않는다.
2. **무음 장면 고르기(`scenes`)를 로컬로 옮길까.** 재지 않았다. 후보 이미지가 수십 장이면 `num_ctx 16384`를 넘을 수 있다. 재서 95%를 넘으면 `CUTPICK_LLM_ROUTE=scenes=local`로 옮긴다.
3. **긴 자막.** 측정 자막은 6~15분(2,571~7,642자)이었다. 90분 영상 자막은 `num_ctx 16384`를 넘을 수 있고 Ollama는 넘친 앞부분을 잘라 낸다. 말 판정·분위기는 일부만 보고도 대개 맞지만, 넘는지 확인하는 측정이 필요하다.
4. **split 보정 실험.** 따로 진행 중이다. 통과하면 `split=local`로 바꾸고 2장 표를 고친다.

## 7. 하지 않는 것

- 검열 해제판, Ollama를 이 PC 밖에 열기, 모델 미세 조정
- 프롬프트를 로컬 모델에 맞춰 바꾸기
- 백엔드 컨테이너 변경(LLM은 작업자·devlog만 쓴다)

## 8. 검증

- `worker/tests/test_llm_local.py`: 가짜 HTTP로 요청 본문(도구 없음, `format`·`think`·`keep_alive`·옵션), 주소·모델 환경 변수, 이미지 base64 전달, 연결 오류·시간 초과·HTTP 500 → `LlmError`, JSON 아님 → `LlmOutputError`와 한 번 다시 묻기, 로컬 호출이 GPU 잠금을 잡는지(다른 프로세스는 기다림), 잠금 안에서 다시 잡아도 멈추지 않는지, 기본 라우팅·설정 값·틀린 값, split 기본 claude(API 키 경로)와 키 없을 때 오류, `split=local` 전환.
- `worker/tests/test_llm.py`: 작업자 단계는 `CUTPICK_LLM_AUTH`가 비거나 `login`이어도 `--bare`와 API 키로 돌고, 키가 없으면 실행하지 않는다. 로그인 모드 격리 검사는 `run_claude`를 바로 부르는 경로(devlog)로 옮겼다.
- 실제 Ollama 통합 확인은 이번에 하지 않았다(같은 시각 split 보정 실험이 Ollama와 GPU 잠금을 쓰고 있었다). 단위 설치 뒤 사람이 9장 확인 명령으로 본다.

## 9. 사람이 할 일과 확인

- Anthropic Console에서 API 키 발급 → `worker/.env`에 `ANTHROPIC_API_KEY=` 입력(`CUTPICK_LLM_AUTH`는 작업자에 쓰이지 않는다)
- `sudo cp worker/deploy/cutpick-ollama.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now cutpick-ollama`
- 확인: `curl -s http://127.0.0.1:11434/api/tags`에 `qwen3.5:9b`가 보이는지, 작업자 재시작 뒤 말 영상 하나를 넣어 `journalctl -u cutpick-worker`에 오류가 없는지
