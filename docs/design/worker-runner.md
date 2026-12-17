# 작업자 설계: 폴링 루프와 GPU PC 실행

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 결정(사용자, 2026-12-04): 이번에는 뼈대만 만든다. 폴링 루프, 작업 종류별 처리기 자리, 이미 있는 LLM으로 `plan` 처리기, `.env.example`, 실행 안내. 전처리·분석·렌더 처리기는 다음 작업으로 만든다(`docs/plans/planA.md` 9장). 2026-12-08부터 개인 프로젝트다. 맥북 → GPU PC 접속은 같은 공유기(LAN) SSH만 쓴다. GPU PC 운영체제는 미정이라 Ubuntu와 Windows(WSL2)를 모두 적는다. 계약은 `docs/spec/editing-worker-contract.md`, LLM은 `docs/design/worker-llm.md`.

## 1. 구성 (`worker/runner/`)

| 파일 | 맡는 일 |
| --- | --- |
| `config.py` | 환경 변수 읽기(2장). 필수 값이 없으면 시작하지 않는다 |
| `client.py` | 계약의 HTTP 다섯 개(claim, heartbeat, artifact-urls, complete, fail). `X-Worker-Token`을 붙이고, 409 `LeaseLost`는 `LeaseLost` 예외로 바꾼다 |
| `loop.py` | 받기 → 처리 → 보고를 반복한다(3장) |
| `gpu_lock.py` | GPU 잠금 `gpu_lock()`(3장 6)과 studio·devlog가 쓰는 `gpu_lock_wait()`·`GpuBusy` |
| `handlers/__init__.py` | `{kind: 처리기}` 목록. 처리기는 `(job, ctx) -> result`이고 `ctx`로 산출물 URL과 원본 URL을 얻는다 |
| `handlers/plan.py` | `plan` 처리기(4장) |
| `handlers/compose.py` | `compose` 처리기: 사진과 프롬프트로 홍보 영상 장면 구성표를 쓴다(`docs/design/promo-video.md` 7장) |
| `handlers/promo_render.py` | `promo_render` 처리기: 구성표와 사진으로 홍보 영상 `shorts/promo-1.mp4`를 만든다. 곡이 없으면 무음 트랙(`docs/design/promo-video.md` 7장) |
| `__main__.py` | `python -m runner`로 실행 |

새 의존성은 `httpx`(고정 버전) 하나다.

## 2. 설정 (`worker/.env`)

| 키 | 기본값 | 뜻 |
| --- | --- | --- |
| `CUTPICK_API_BASE` | 없음(필수) | 예 `https://api.cutpick.co.kr`. 끝에 `/api`를 붙이지 않는다 |
| `WORKER_TOKEN` | 없음(필수) | 백엔드 `.env`의 `WORKER_TOKEN`과 같은 값 |
| `WORKER_NAME` | 호스트 이름 | `worker_id` = `{WORKER_NAME}-{pid}-{시작 시각}`. 계약대로 프로세스마다 다르다 |
| `WORKER_KINDS` | 처리기가 있는 종류 전부 | 쉼표 목록. 처리기가 없는 종류는 받지 않는다(큐에 그대로 남는다) |
| `POLL_SECONDS` | 5 | 받을 작업이 없을 때(204) 기다리는 시간 |
| `HEARTBEAT_SECONDS` | 300 | 처리 중 리스 연장 간격. 서버 리스(기본 1800초)보다 충분히 짧게 둔다 |
| `CUTPICK_GPU_LOCK` | `/tmp/cutpick-gpu.lock` | GPU 잠금 파일(3장 6). 테스트만 바꾼다 |
| `CUTPICK_STT_BACKEND` | `auto` | 받아쓰기: `auto`(mlx_whisper가 있으면 mlx, 없으면 faster-whisper, CUDA가 보이면 GPU) · `mlx` · `faster`(`docs/design/worker-linux-gpu.md` 2.3) |
| `CUTPICK_ANALYSIS_CACHE_DIR`·`_MB`·`_DAYS` | `~/.cache/cutpick/analysis`, 200, 7 | 분석 결과 캐시(`docs/design/worker-analysis-cache.md`). MB나 DAYS가 0이면 끈다. DAYS 상한 14 |
| `CUTPICK_STT_MODEL` | 비움 | 받아쓰기 모델 이름이나 로컬 경로. 비우면 맥 `mlx-community/whisper-large-v3-turbo`, GPU·CPU `large-v3-turbo`(CPU는 int8) |

## 3. 루프 동작

1. `claim`. 204면 `POLL_SECONDS` 쉬고 다시. 네트워크 오류·5xx는 5초부터 두 배씩 최대 60초까지 늘려 쉬고 다시.
2. 작업을 받으면 별도 스레드가 `HEARTBEAT_SECONDS`마다 heartbeat를 보내고, 새 `source_url`이 오면 바꿔 둔다.
3. 처리기를 부른다.
   - 성공: `complete`. 응답을 못 받으면 같은 본문으로 다시 보낸다(계약상 안전).
   - `complete`가 422 `InvalidJobResult`: 처리기 버그다. `fail(retryable=false)`.
   - `complete`를 끝내 못 보내면 fail로 돌린다: 5xx·연결 오류가 세 번 이어지면 `fail(retryable=true)`, `LeaseLost`가 아닌 4xx면 `fail(retryable=false)`. 오류 문구에 실제 원인을 담고, fail도 못 보내면 로그만 남긴다(리스 만료 뒤 다시 처리).
   - 처리기가 `Retryable` 예외를 내면 `fail(retryable=true)`, `Rejected(reason, 문구)`를 내면 `fail(retryable=false, reason)`(입력 자체를 받을 수 없음, 예: preprocess가 원본이 60분을 넘을 때 `source_too_long`. 기한 초과로 이미 fail을 보냈으면 다시 보내지 않는다), 그 밖의 예외는 `fail(retryable=false)`. 오류 문구는 2000자로 자른다.
   - 예외(감싼 원인 포함) 문구가 CUDA 메모리 부족이면(torch `CUDA out of memory`, ctranslate2 `CUDA failed with error out of memory`, onnxruntime `CUDA failure 2: out of memory`·`Failed to allocate memory for requested buffer`, `CUDA_ERROR_OUT_OF_MEMORY` 등, `loop.py`의 `CUDA_OOM_MARKERS`) `fail(retryable=true)`. 다른 GPU 작업이 끝나면 풀릴 수 있어서다.
   - 기한: 작업 종류별 최대 실행 시간(`DEADLINES`: preprocess·analyze·render 90분, plan 30분, compose 15분, promo_render 30분)을 heartbeat 스레드가 지킨다. 넘기면 리스 연장을 멈추고 `fail(retryable=true, "작업 시간 초과(<종류> <분>분)")`을 보낸 뒤, 이 프로세스의 자식·손자 프로세스(ffmpeg, `claude` 등, `/proc`로 찾는다)를 SIGKILL하고 `os._exit(70)`로 끝낸다. 스레드 안의 처리기는 안전하게 멈출 수 없어서다. systemd(`Restart=on-failure`)가 다시 띄운다. 기한은 GPU 잠금을 기다린 시간도 센다.
   - 어느 단계든 `LeaseLost`면 그 작업을 버리고 다음 claim으로 간다(이미 다른 작업자 몫).
4. SIGINT·SIGTERM을 받으면 새 작업을 받지 않고, 처리 중인 작업은 끝내 보고한 뒤 종료한다.
5. 한 번에 작업 하나만 처리한다(GPU 동시 실행 1, `docs/plans/planA.md` 6장).
6. GPU 잠금: 처리기를 부르는 동안 `runner.gpu_lock.gpu_lock()`으로 잠금 파일에 `fcntl.flock` 배타 잠금을 잡는다. devlog·studio 생성도 같은 파일을 잡으므로, 한쪽이 쓰는 동안 다른 쪽은 기다린다(기다리는 동안 heartbeat는 돈다). 프로세스가 죽으면 커널이 잠금을 푼다. 같은 스레드에서 다시 잡으면 기다리지 않고 지나간다(재진입, 작업자 안의 로컬 LLM 호출이 다시 잡는다). 사용법: `from runner.gpu_lock import gpu_lock` → `with gpu_lock(): ...`. devlog·studio는 같은 모듈의 `gpu_lock_wait(wait=30분, every=5초)`로 잡는다. 5초마다 다시 보고 30분 안에 못 잡으면 `GpuBusy`로 포기하며, `{"waited": 초}`를 준다. 이쪽은 재진입하지 않는다.

## 4. `plan` 처리기

입력은 plan payload `{media_kind, transcript}`.

- `speech`: 텍스트가 빈 세그먼트(사용자가 지운 자막)를 빼고, 문장이 원본 길이에 비해 충분하고 `judge_speech`가 말이라고 할 때만(아니면 무음 방식, `docs/design/worker-silent-plan.md` 1장) `split_shorts`로 구간을, `judge_mood`로 분위기를 얻는다. 분위기는 영상 전체에 하나이고 `serious → full_subtitle`, `fun → highlight` 자막 템플릿으로 바꾼다.
- 숏폼마다 `start`·`end` = 고른 첫 세그먼트의 `start`·마지막 세그먼트의 `end`. EDL은 `cuts` 한 구간(`[start, end]`), `subtitles`는 고른 세그먼트를 출력 기준 초(`세그먼트 시각 - start`)로 옮긴 것. `stickers`·`blur_track_ids`·`reframe`는 비우고 `filter`는 `null`(비전 단계가 생기면 채운다).
- `short_id`는 `short-1`부터 순서대로.
- `silent`: 무음 영상의 구간 나누기는 아직 정의되지 않았다(장면 분할은 아직 없다). `fail(retryable=false, "무음 영상 plan 미구현")`.
- LLM 실행 실패(`LlmError`: 시간·비용 초과, 인증)는 `Retryable`로 본다. 출력 검증 실패는 LLM 모듈이 한 번 다시 묻고, 그래도 실패하면 재시도하지 않는다.

## 5. 테스트

- `worker/tests/test_runner.py`: `httpx.MockTransport`로 가짜 서버를 두고 204 대기, 성공 complete, 처리기 예외 → fail(retryable 구분), CUDA 메모리 부족 → fail(retryable=true), 422 → fail, complete 5xx·연결 오류 끝까지 → fail(retryable=true), 그 밖의 4xx → fail(retryable=false), `LeaseLost` → 버림, heartbeat의 `source_url` 교체, 종료 신호, 기한 초과 → fail과 끝내기(가짜 함수 주입), 자식·손자 프로세스 정리, 처리기가 잠금 안에서 도는지를 시험한다.
- `worker/tests/test_gpu_lock.py`: 실제 두 프로세스로 잠금을 기다리는지, 잡은 쪽이 죽으면 풀리는지 시험한다. `gpu_lock_wait`는 바로 잡음, 기다린 뒤 잡고 기다린 시간을 줌, 기한이 지나면 `GpuBusy`, 끝나면 놓음, 작업자 잠금과 서로 막음(작업자가 잡으면 포기, 이쪽이 잡으면 작업자가 기다림)을 본다. 테스트는 `conftest.py`가 잠금 경로를 임시 파일로 바꿔 운영 잠금을 건드리지 않는다.
- `worker/tests/test_plan_handler.py`: 가짜 LLM 실행기로 EDL·시각 계산, 빈 자막 제외, 무음 거부를 시험한다.
- `scripts/check.sh`가 이미 `worker/tests`를 돌린다.

## 6. GPU PC 실행 안내

### 6.1 처음 한 번 (GPU PC)
- Ubuntu: `sudo apt install openssh-server git python3.12-venv ffmpeg`, `sudo systemctl enable --now ssh`.
- Windows: 관리자 PowerShell에서 `wsl --install -d Ubuntu`로 WSL2를 깔고, 그 안에서는 위 Ubuntu 순서를 따른다. 맥북에서 접속은 Windows의 OpenSSH 서버(설정 → 시스템 → 선택적 기능 → OpenSSH 서버)로 받고, 접속 뒤 `wsl`로 들어간다. NVIDIA 드라이버는 Windows 쪽에만 깔면 WSL 안에서 GPU가 보인다(`nvidia-smi`로 확인).
- GPU 확인: `nvidia-smi`.
- 저장소: `git clone`(비공개 저장소라 GPU PC에 GitHub 배포 키나 `gh auth login` 필요) → `cd worker && python3 -m venv .venv && uv pip install --python .venv/bin/python -r requirements-gpu.txt --excludes excludes-gpu.txt`(GPU가 없으면 `requirements-cpu.txt`, `--excludes` 없이). `--excludes`는 faster-whisper가 끌어오는 CPU용 `onnxruntime`이 `onnxruntime-gpu`를 덮어쓰지 않게 뺀다. pip에는 이 기능이 없어 uv로 깐다. 받아쓰기 가중치는 `scripts/fetch_whisper.sh`. 얼굴 모델(`scripts/fetch_models.sh`), 스티커 그림(`scripts/fetch_stickers.sh`), 사진 홍보 영상의 배경음악(`scripts/fetch_music.sh`)과 AI 음성(`scripts/fetch_tts.sh`)도 받는다. 스티커 그림이 없으면 스티커가 든 재미 숏폼의 render가 실패한다.
- `worker/.env`를 2장대로 채운다. `ANTHROPIC_API_KEY`도 넣는다. `claude` CLI가 필요하다(`npm i -g @anthropic-ai/claude-code`).

### 6.2 맥북에서 접속 (같은 공유기)
- GPU PC IP 확인: Ubuntu `ip -4 addr`, Windows `ipconfig`. 공유기 설정에서 이 PC에 고정 IP(DHCP 예약)를 주면 바뀌지 않는다.
- 맥북에서 키 만들기·등록: `ssh-keygen -t ed25519` → `ssh-copy-id <사용자>@<IP>`(Windows는 `C:\Users\<사용자>\.ssh\authorized_keys`, 관리자 계정이면 `C:\ProgramData\ssh\administrators_authorized_keys`에 공개키를 붙인다).
- `~/.ssh/config`에 별칭을 둔다:
  ```
  Host gpu
    HostName <GPU PC IP>
    User <사용자>
  ```
  이후 `ssh gpu`. VS Code는 Remote-SSH 확장으로 `gpu`에 붙으면 GPU PC의 코드를 바로 편집·실행할 수 있다.
- 키 접속이 되면 GPU PC의 비밀번호 로그인을 끈다(`PasswordAuthentication no`).

### 6.3 작업자 실행
- 시험: `ssh gpu` → `cd short-form/worker && .venv/bin/python -m runner`.
- 상시 실행: `tmux new -s worker`에서 위 명령을 띄우고 `Ctrl-b d`로 떼어 둔다(`tmux attach -t worker`로 다시 본다). 재부팅 뒤에도 자동으로 뜨게 하려면 Ubuntu는 systemd 서비스로 둔다(예시 파일을 `worker/deploy/cutpick-worker.service`에 둔다).
- 학습·실험은 같은 SSH 세션에서 돌린다. 작업자와 같은 GPU를 쓰므로 학습 중에는 작업자를 멈춰 둔다(`tmux attach` 후 Ctrl-C, 처리 중인 작업은 끝내고 멈춘다). 실험 절차는 `loop/CLAUDE.md`를 따른다.

### 6.4 맥북에서 실행 (Apple Silicon)
- 설치: `worker/requirements.txt`와 `worker/requirements-dev.txt`에 더해 맥 전용 `worker/requirements-mac.txt`(mlx-whisper, onnxruntime)를 깐다. 가상환경에 pip가 없어 `uv pip install --python worker/.venv/bin/python -r worker/requirements-mac.txt`를 쓴다. ffmpeg가 필요하다.
- 모델: 받아쓰기 모델 `whisper-large-v3-turbo`(약 1.6GB)는 처음 analyze 때 huggingface 캐시에 내려받고 이후 캐시를 쓴다.
- 부담: 다른 일을 방해하지 않게 `nice -n 10`으로 띄운다. FFmpeg `-threads 4` 이하, 인코더 `h264_videotoolbox`, 작업은 하나씩이다.
- 영상 한 개를 바로 숏츠로(백엔드 없이): `cd worker && nice -n 10 .venv/bin/python -m runner.local samples/<영상>.mp4 --out out/<이름> [--channel "채널 이름"] [--url <링크>]`. preprocess, analyze, plan, render를 차례로 돌린다. 자막 검토는 건너뛰고 받아쓴 그대로 쓴다. 숏츠는 `out/<이름>/shorts/`, 요약은 `report.json`, 숏폼별 EDL은 `artifacts/edl/<short_id>.json`이다. `out/`과 `samples/`는 git이 무시한다.
- 로컬 백엔드와 폴링: 로컬 백엔드(8001, 8001이 쓰이면 다른 포트)를 띄우고 `worker/.env`의 `CUTPICK_API_BASE`를 그 주소로 둔 뒤 `nice -n 10 .venv/bin/python -m runner`. 운영 컨테이너 주소에는 붙이지 않는다.
- LLM: 작업별로 로컬 Ollama 또는 `claude -p`(API 키만)를 부른다(`docs/design/worker-local-llm.md`). `claude -p`로 가는 작업(기본 split·scenes)은 `ANTHROPIC_API_KEY`가 있어야 돌고, 없으면 그 작업이 실패한다. 구독 로그인으로 넘어가지 않는다. 키 없이 맥북에서 돌리려면 `CUTPICK_LLM_ROUTE=local`(Ollama 필요).
- 운영(GPU PC)은 `worker/.env`에 `ANTHROPIC_API_KEY`를 두고 `cutpick-ollama.service`를 띄운다.
- 실행해 본 결과는 `docs/review-verification/worker-mac-pipeline.md`.

## 7. 이번에 하지 않는 것

- `preprocess`·`analyze`·`render` 처리기(다음 작업, `docs/plans/planA.md` 9장). 처리기 자리와 `ctx`(원본 URL, 산출물 URL 발급)만 만들어 둔다.
- 무음 영상의 plan, 대기 작업 시간 제한(백엔드 과제), Docker 이미지(기획 7.1).
