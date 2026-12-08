---
name: worker-dev
description: GPU 작업자(worker/)를 로컬이나 GPU PC에서 띄우거나 테스트할 때, 새 작업 종류 처리기(preprocess·analyze·render 등)를 추가할 때 쓴다. 가상환경, pytest, python -m runner 실행, 토큰 확인, GPU PC SSH 절차.
---

# 작업자 개발

모든 명령은 저장소 루트 기준이다. 설계는 `docs/design/worker-runner.md`, 계약은 `docs/spec/editing-worker-contract.md`, LLM 단계는 `docs/design/worker-llm.md`.

## 1. 가상환경 (처음 한 번)
가상환경에 pip가 없으므로 uv로 설치한다.
```bash
cd worker && uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements-dev.txt
```
의존성을 추가하면 `requirements.txt`(실행)나 `requirements-dev.txt`(테스트)에 버전을 고정해 적는다.

## 2. 테스트
```bash
cd worker && .venv/bin/python -m pytest -q
```
- 테스트는 가짜 실행기·`httpx.MockTransport`로 돈다. 실제 API를 부르는 테스트는 `CUTPICK_LLM_LIVE=1`일 때만 돌고 비용이 드니 사람에게 묻고 켠다.
- 작업을 끝내기 전에는 `./scripts/check.sh`.

## 3. 실행
```bash
cd worker && .venv/bin/python -m runner
```
- 값은 `worker/.env`에서 읽는다. **`.env`는 읽지 않는다.** 키 목록은 `worker/.env.example`을 보고, 값은 사람에게 요청한다.
- 로컬 백엔드에 붙일 때 `CUTPICK_API_BASE`는 로컬 서버 주소(예 `http://localhost:8001`)이고 끝에 `/api`를 붙이지 않는다.
- 401로 바로 멈추면 `WORKER_TOKEN`이 백엔드 값과 다르다. 값을 직접 보지 말고, 사람이 두 파일 값을 비교하도록 명령을 안내한다. 백엔드는 시작할 때만 토큰을 읽으므로 바꾼 뒤 서버를 다시 띄운다.
- 받을 작업이 없으면 204를 받고 `POLL_SECONDS`마다 다시 묻는다. 정상이다.

## 4. 새 작업 종류 처리기 추가
1. 계약(`docs/spec/editing-worker-contract.md`)에서 그 종류의 payload와 result 형식을 확인한다. 계약을 바꿔야 하면 먼저 사람에게 묻는다.
2. `worker/runner/handlers/<kind>.py`에 `handle_<kind>(job, ctx)`를 만든다. 원본은 `ctx.source_url`, 산출물 업로드 URL은 `ctx.artifact_urls(put, get)`.
3. 잠깐 장애(네트워크, 시간 초과)는 `Retryable`, 입력 자체가 잘못된 경우는 그 밖의 예외(재시도 안 함)로 낸다.
4. `worker/runner/handlers/__init__.py` 목록에 등록한다.
5. `worker/tests/test_<kind>_handler.py`에 가짜 입력으로 테스트를 쓴다(GPU·모델 없이 돌아야 한다).
6. 한 번에 작업 하나만 처리한다(GPU 동시 실행 1).

## 5. GPU PC
- 접속: `ssh gpu`(설정은 `docs/design/worker-runner.md` 6.2절). 처음 준비는 6.1절.
- 상시 실행: `tmux new -s worker` → 실행 → `Ctrl-b d`. 다시 보기 `tmux attach -t worker`.
- 학습·실험 중에는 작업자를 멈춘다(같은 GPU). 실험 절차는 `loop/CLAUDE.md`.
