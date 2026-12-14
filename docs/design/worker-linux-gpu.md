# 작업자 설계: 리눅스 GPU·CPU 경로

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 상태: 승인됨(2026-12-11, 8장·7장의 질문은 모두 문서의 추천 답으로). 2026-12-11 작성. 같은 날 맥에서 할 수 있는 데까지 구현했다(받아쓰기 고르기, 인코더 고르기, requirements, 가중치 받기). 맥 CPU 측정은 `docs/review-verification/worker-linux-gpu.md`. 기획 근거는 `docs/plans/planA.md` 6장(STT·렌더링 표), 7.1(CPU 대체 경로), 8장(GPU PC 실행 남음), 9장 1단계, 12장. 실행 안내는 `docs/design/worker-runner.md` 6장.

## 1. 목표와 범위

- 같은 `worker/` 코드가 세 장비에서 돈다.
  - 맥(Apple Silicon): 지금 그대로. mlx-whisper, `h264_videotoolbox`.
  - 리눅스 GPU(Ubuntu 또는 Windows WSL2, NVIDIA): faster-whisper CUDA, `h264_nvenc`.
  - CPU만 있는 장비(GPU 고장 대비, 클라우드 CPU): faster-whisper CPU int8, `libx264`.
- 바뀌는 곳은 받아쓰기 고르기(`worker/stt/`), 인코더 고르기(`worker/render/compose.py`의 `video_encoder`), requirements, 모델 받기 스크립트, 배포 예시뿐이다. 처리기(`runner/handlers/`)와 계약(`docs/spec/editing-worker-contract.md`)은 바꾸지 않는다.
- 범위 밖: 학습·파인튜닝, 얼굴 찾기의 GPU 가속(YuNet·SFace는 지금처럼 `cv2` CPU, `docs/design/worker-face-blur.md` 2장), NVDEC(3.3), 번호판·리프레이밍 모델, 클라우드 GPU 실제 띄우기.

## 2. 받아쓰기

### 2.1 백엔드와 모델

| 장비 | 백엔드 | 모델 | 계산 형식 |
| --- | --- | --- | --- |
| 맥 | mlx-whisper(지금 `mlx_transcriber`) | `mlx-community/whisper-large-v3-turbo` | mlx 기본 |
| 리눅스 GPU | faster-whisper(CTranslate2) | large-v3-turbo | `cuda`, `float16` |
| CPU | faster-whisper | large-v3-turbo(7.1 측정으로 정함) | `cpu`, `int8` |

- 고른 안: faster-whisper. planA 6장이 이미 고른 도구이고, 같은 패키지 하나로 CUDA와 CPU를 모두 덮는다. 단어 타임스탬프와 Silero VAD가 들어 있다.
- 다른 안: openai-whisper(PyTorch). torch가 무겁고(수 GB) 느리다. whisper.cpp는 파이썬 바인딩을 따로 고정해야 하고 단어 타임스탬프 모양이 다르다.
- CPU 모델: turbo int8로 정했다(8장 질문 3, 2026-12-11 맥 M5 측정). planA 7.1의 small int8보다 mlx와 일치 CER이 낮고(세 영상 합산 10.0% 대 18.2%, `myMw9XIPGTc`에서 13.4%p 차이) 문장 시작 차이도 작다(중앙값 40~100ms 대 110~260ms). 시간은 몇 배가 아니라 1.8배(실시간의 5.3배 대 9.3배), 최대 메모리는 2.4GB 대 1.5GB다.

### 2.2 `Transcriber`에 끼우는 법

지금 `Transcriber = Callable[[Path], list[SttSegment]]`이고 `handle_analyze`(`worker/runner/handlers/analyze.py`)가 `transcribe or mlx_transcriber()`로 기본값을 잡는다. `runner.local`은 `transcribe=None`을 넘겨 같은 기본값을 쓴다.

- `worker/stt/faster.py`를 새로 두고 `faster_transcriber(model, device, compute_type) -> Transcriber`를 만든다. `mlx_transcriber`처럼 `faster_whisper`는 함수 안에서만 import한다(맥·CI에서 패키지 없이 import가 깨지지 않게).
- 안에서 `WhisperModel(model, device=..., compute_type=...)`을 한 번 만들고 `model.transcribe(str(wav), language="ko", word_timestamps=True, condition_on_previous_text=False, vad_filter=...)`을 부른다. 결과는 지연 생성기라 `list()`로 다 받는다.
- 세그먼트를 `{"start", "end", "text", "words", "avg_logprob", "no_speech_prob", "compression_ratio"}` dict로 바꿔 기존 `drop_non_speech`에 그대로 넣는다. 단어는 `w.start`, `w.end`, `w.word.strip()`로 `Word`를 만든다. 그래서 출력은 `SttSegment`·`Word` 모양이 mlx와 같고, `drop_hallucinations`(무음 겹침·`MADE_UP_PHRASES`)도 처리기에서 지금처럼 돈다.
- `worker/stt/whisper.py`에 `default_transcriber() -> Transcriber`를 두고 `handle_analyze`의 기본값만 `mlx_transcriber()`에서 이것으로 바꾼다. `mlx_transcriber`·`drop_non_speech`·`drop_hallucinations`는 그대로 둔다.
- 모델은 처음 부를 때 한 번만 올린다(작업마다 다시 올리면 GPU에서 수 초씩 낭비). `default_transcriber`가 만든 함수를 `functools.lru_cache`로 한 번만 만든다.

### 2.3 고르는 조건

- 고른 안: 환경 변수 하나에 자동 감지 기본값.
  - `CUTPICK_STT_BACKEND` = `auto`(기본) | `mlx` | `faster`.
  - `auto`: `mlx_whisper`를 import할 수 있으면 `mlx`. 아니면 `faster`이고 `ctranslate2.get_cuda_device_count() > 0`이면 GPU 줄, 아니면 CPU 줄(2.1 표).
  - `CUTPICK_STT_MODEL`(선택): 표의 모델 대신 쓸 이름이나 로컬 경로. 비우면 표의 값.
  - `worker/.env.example`에 두 줄을 더한다(`docs/design/worker-runner.md` 2장 표에도).
- 조용히 내려가지 않는다: GPU가 보이는데 CUDA 모델 올리기가 실패하면(cuDNN 없음 등) CPU로 바꾸지 않고 예외로 작업을 실패시킨다. 10분 영상이 CPU로 몰래 넘어가면 기준 시간(planA 11장 15분)을 넘기고 원인도 숨는다. CPU는 GPU가 아예 안 보일 때나 `CUTPICK_STT_BACKEND`로 명시할 때만 쓴다.
- 다른 안: 자동 감지만(설정 없음). 맥에서 faster CPU를 비교하는 7장 측정을 할 수 없다. 설정만(자동 없음): 장비마다 `.env`를 꼭 써야 하고 맥 기본 동작이 바뀐다.

### 2.4 VAD

- 고른 안: faster 경로는 `vad_filter=True`(Silero, faster-whisper에 onnx로 들어 있고 이미 고정된 `onnxruntime`으로 돈다). 기본 매개변수를 쓰고 바꾸지 않는다. planA 6장이 "VAD 없으면 무음·음악에서 지어낸다"고 정했다. 시각은 faster-whisper가 원본 시간선으로 되돌려 준다.
- `drop_non_speech`·`drop_hallucinations`는 VAD와 함께 그대로 둔다(겹쳐 걸러도 해가 없다).
- 다른 안: 끄고 mlx와 똑같이 맞춘다. 비교는 쉽지만 기획 결정과 어긋난다. 7장에서 켠 것·끈 것을 둘 다 재서 VAD가 말 앞뒤를 잘라 먹는지 본다.
- mlx 경로에는 VAD를 넣지 않는다(이번 범위 밖, 지금 결과가 검증 기록에 있다).

## 3. 인코더

### 3.1 고르기 규칙 (`video_encoder`)

지금은 `ffmpeg -encoders` 목록에 `h264_videotoolbox`가 있으면 그것, 아니면 `libx264 -preset veryfast`. `build_command`, `build_encode_command`, `worker/render/promo.py`가 모두 이 함수를 쓰므로 이 함수만 고친다.

1. `h264_videotoolbox`가 목록에 있으면 지금처럼.
2. `h264_nvenc`가 목록에 있고 시험 인코딩이 성공하면 `["-c:v", "h264_nvenc", "-preset", "p4"]`. 뒤에 붙는 `-b:v 8M`은 그대로 쓴다.
3. 아니면 `libx264 -preset veryfast`.

- 시험 인코딩: `ffmpeg -v error -f lavfi -i color=black:s=256x256:d=0.1 -c:v h264_nvenc -f null -`이 0으로 끝나는지. Ubuntu apt의 ffmpeg는 GPU가 없어도 목록에 `h264_nvenc`를 넣으므로 목록만 보면 CPU 장비에서 렌더가 깨진다. 결과는 지금처럼 `lru_cache`로 프로세스당 한 번만 잰다.
- 출력은 이미 `format=yuv420p`로 끝나 NVENC가 그대로 받는다.

### 3.2 실패 시 내려가기

- 고른 안: 시작 때 한 번 시험하고 그 결과로만 고른다. 실제 인코딩 중 NVENC가 실패하면 지금처럼 `_ffmpeg_error`로 작업이 실패하고, 루프가 `retryable` 규칙대로 보고한다. 명령마다 libx264로 다시 돌리는 분기는 넣지 않는다(코드가 두 갈래가 되고, 드라이버가 망가진 상태를 숨긴다).
- 다른 안: 명령 실패 시 libx264로 한 번 더. 하나씩 처리(GPU 동시 1)라 GeForce 동시 세션 한도에 걸릴 일이 없어 이득이 작다.
- `CUTPICK_VIDEO_ENCODER` 같은 강제 설정은 넣지 않는다. 필요해지면 그때 더한다.

### 3.3 NVDEC

- 고른 안: 하지 않는다. 필터 그래프(컷 `trim`, 흐린 배경, HDR→SDR `scale`, 덧씌우기)가 모두 CPU 필터라 GPU로 푼 프레임을 다시 내려받아야 하고(`hwdownload`), 1080p 10분 입력에서는 디코딩이 병목일 가능성이 낮다. 얼굴 흐림 경로는 raw RGB를 파이썬으로 받으므로(`build_decode_command`) 더욱 이득이 없다.
- 다른 안: `-hwaccel cuda`. 7장 10분 측정에서 렌더가 기준을 넘고 디코딩이 원인일 때 다시 본다.
- `THREADS = "4"`(맥북 부담 한도)도 이번에는 그대로 둔다. GPU PC에서 CPU 필터가 병목이면 측정 뒤 환경 변수로 뺀다.

## 4. requirements 정리

| 파일 | 내용 | 누가 깐다 |
| --- | --- | --- |
| `requirements.txt` | 공통 실행: 지금 다섯 개 + `opencv-python-headless==5.1.0.95`(맥에서 옮김) | 모든 장비, CI |
| `requirements-dev.txt` | 그대로(`-r requirements.txt` + pytest). CI는 `requirements-cpu.txt`의 `onnxruntime` 고정 버전을 함께 깐다 | 개발·CI |
| `requirements-mac.txt` | `-r requirements.txt` + `mlx-whisper`, `mlx` | 맥 |
| `requirements-cpu.txt`(새) | `-r requirements.txt` + `faster-whisper`, `ctranslate2`, `av==18.0.0`(av 19는 faster-whisper 1.2.1이 넘기는 `metadata_errors` 인자를 몰라 받아쓰기가 깨진다) | CPU 장비, 맥에서 비교할 때 |
| `requirements-gpu.txt`(새) | `-r requirements-cpu.txt` + `nvidia-cublas-cu12`, `nvidia-cudnn-cu12`(버전은 맥에서 리눅스 x86_64로 의존성을 풀어 정했고 GPU PC 설치 때 확인) | 리눅스 GPU(systemd 안) |

- 버전은 기존처럼 `==`로 고정한다. 숫자는 설치 승인 뒤 실제로 깐 버전을 적는다(지금 적지 않는다).
- opencv를 공통으로 옮기는 이유: 얼굴 흐림은 세 장비 모두에서 같아야 하고 headless 휠은 리눅스·맥 둘 다 있다. 영향: CI도 `cv2`를 깔게 되어 지금 `cv2`가 없어 건너뛰던 테스트 중 모델 파일이 필요 없는 것이 돌기 시작한다. 모델 파일이 필요한 테스트는 계속 건너뛴다. 다른 안(맥·리눅스 파일에 각각 적기)은 같은 줄이 두 곳에 생긴다.
- 파일을 장비(OS)가 아니라 계산 장치(cpu/gpu)로 나누는 이유: 리눅스라도 GPU가 없을 수 있고, 맥에서 7장 CPU 비교에 같은 파일을 쓴다. 다른 안 `requirements-linux.txt` 하나는 CPU 장비에도 수백 MB의 CUDA 라이브러리를 깐다.
- pip로 깐 cuBLAS·cuDNN은 CTranslate2가 찾도록 `LD_LIBRARY_PATH`에 넣어야 할 수 있다(확인 필요). systemd 파일에 `Environment=`로 적는다.
- 라이선스 표(`docs/design/third-party-assets.md` 5장)의 opencv 고정 위치를 `worker/requirements.txt`로 고치고, faster-whisper·CTranslate2(MIT), NVIDIA CUDA 라이브러리(NVIDIA 라이선스, 재배포하지 않음) 줄을 더한다.

## 5. 모델 받기

- 고른 안: `worker/scripts/fetch_whisper.sh`를 새로 두고 `fetch_tts.sh`와 같은 방식(경로·sha256 목록, `.part`로 받아 확인 뒤 이름 바꾸기, 다르면 지우고 멈춤)으로 Hugging Face `resolve/main/<파일>`에서 받는다. 저장 위치는 `worker/assets/models/faster-whisper/<모델>/`(git 무시). `faster_transcriber`는 이 폴더가 있으면 로컬 경로를, 없으면 이름을 넘긴다(그러면 faster-whisper가 HF 캐시에 받는다, 개발용).
- 받을 파일(CTranslate2 변환본): `model.bin`, `config.json`, `tokenizer.json`, 어휘 파일(small은 `vocabulary.txt`, turbo는 `vocabulary.json`), turbo는 `preprocessor_config.json`도(128 mel). 저장소는 faster-whisper 1.2.1 소스의 모델 표를 따른다: small은 `Systran/faster-whisper-small`, large-v3-turbo는 표에 `mobiuslabsgmbh/faster-whisper-large-v3-turbo`로 적혀 있지만 Hugging Face에서 `dropbox-dash/faster-whisper-large-v3-turbo`로 옮겨졌고(옛 이름은 307 이동) 스크립트는 새 이름에서 받는다. 둘 다 모델 카드 라이선스 MIT.
- sha256은 처음 받은 파일 기준으로 스크립트에 고정한다(`fetch_models.sh` 방식). 리눅스에는 `shasum`이 없을 수 있어 `sha256sum`을 함께 지원한다.
- 다른 안: 맥처럼 고정 없이 HF 캐시. 운영 장비에서 저장소가 바뀌면 결과가 몰래 달라진다. R2 `models/`에 올려 두는 일은 `docs/design/third-party-assets.md` 1장대로 GPU 장비 설치 때 한다(이번 범위 밖).
- `docs/design/third-party-assets.md` 1장 표에 더할 줄(라이선스는 받기 전에 저장소에서 직접 확인):

| 쓰임 | 이름·버전 | 출처 | 라이선스 | 받기·해시 고정 |
| --- | --- | --- | --- | --- |
| 받아쓰기(GPU·CPU) | faster-whisper `large-v3-turbo`(CTranslate2) | huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo | MIT | `worker/scripts/fetch_whisper.sh` |
| 받아쓰기(비교용) | faster-whisper `small`(CTranslate2) | huggingface.co/Systran/faster-whisper-small | MIT | `worker/scripts/fetch_whisper.sh` |
| 음성 구간(VAD) | Silero VAD(faster-whisper 패키지 안 onnx) | faster-whisper 패키지 | MIT | 패키지 버전 고정으로 대신 |

## 6. 실행·배포

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A. systemd + venv | 지금 `worker/deploy/cutpick-worker.service` 그대로, `pip install -r requirements-gpu.txt`. 호스트에 NVIDIA 드라이버, apt `ffmpeg` | 파일이 이미 있다. 내일 바로 된다. `claude` CLI·로그를 호스트에서 그대로 본다 | 장비마다 설치가 손으로. Ubuntu 24.04 apt ffmpeg는 6.x라 `hdr_to_sdr_supported`가 거짓이 되어 아이폰 HDR 원본이 바랜다. WSL2는 systemd를 켜야 한다(`/etc/wsl.conf`) |
| B. Docker(CUDA 이미지) | `nvidia/cuda` cuDNN runtime 이미지 + ffmpeg 8 정적 빌드 + `claude` CLI, 모델은 볼륨, `--gpus all`, `restart: unless-stopped` | planA 7.1의 "Docker 이미지" 그대로. 클라우드 GPU에서 같은 이미지. ffmpeg·CUDA 버전이 고정된다 | 이미지·nvidia-container-toolkit 준비가 오늘·내일 일로는 크다. 컨테이너 안 `claude` 인증은 `api_key`만 현실적. 디버깅이 한 겹 늘어난다 |
| C. tmux 손 실행 | `docs/design/worker-runner.md` 6.3 | 아무것도 더 안 만든다 | 재부팅에 안 뜬다. 첫 시험용일 뿐 |

- 추천: A. 9장 1단계 검증(204 받기)과 10분 측정을 내일 바로 할 수 있다. 서비스 파일에 `Environment=LD_LIBRARY_PATH=...`(4장)만 더한다. 운영 폴링은 `CUTPICK_LLM_AUTH=api_key`와 `ANTHROPIC_API_KEY`(`docs/design/worker-runner.md` 6.4).
- HDR 문제는 A 안에서도 ffmpeg 8 정적 빌드(NVENC 포함)를 `/usr/local/bin`에 두면 풀린다. 받기는 승인 뒤(8장 질문 4).
- B는 1단계가 끝나고 클라우드 GPU 대체를 확인할 때(planA 12장) 따로 설계한다.

## 7. 검증

### 7.1 오늘 맥북 CPU (설치 승인 뒤)

- 준비: `requirements-cpu.txt`를 맥 venv에 더 깔고 small·turbo int8 가중치를 받는다.
- 기준값: 이미 있는 mlx 결과 `worker/out/<id>/artifacts/analysis/stt.json`(거르기까지 끝난 것). 말하는 샘플 셋 `6eSgPriznPQ`(395초, 102문장), `RUdr1uxnZwk`(586초, 257문장), `myMw9XIPGTc`(604초, 188문장). mlx가 정답은 아니므로 "일치도"로 본다.
- 같은 wav(`_extract_wav`와 같은 16kHz 모노)에 `faster_transcriber`를 small int8, turbo int8, 각각 VAD 켬·끔으로 돌리고 `drop_hallucinations(…, silences(src))`까지 같게 거친다.
- 잴 것(비교 스크립트는 `worker/out/` 아래 결과만 남기고 새 의존성 없이 편집 거리를 직접 잰다):
  - 문장 수, 글자 수(공백·문장 부호 제외, `_normalize` 기준).
  - 전체 글을 이어 붙인 일치 CER(mlx를 기준으로).
  - 단어 타임스탬프: 모든 단어가 `start ≤ end`이고 자기 문장 구간 안인지, 문장 시작 시각 차이의 중앙값.
  - 무음 샘플 `silent-barcelona`·`silent-camping`에서 남는 문장 수(0이어야 한다).
  - 걸린 시간(실시간 배수).
- 통과 제안: turbo int8 일치 CER 10% 이하, small int8 20% 이하, 문장 수 ±30% 안, 무음 샘플 0문장, 시작 시각 차이 중앙값 200ms 이하(planA 11장 싱크 기준). 결과는 `docs/review-verification/`에 실행한 것만 적는다.
- 코드 테스트(설치 없이 CI에서 도는 것): `worker/tests/test_analyze_handler.py` 옆에 가짜 `WhisperModel`로 dict 변환·`drop_non_speech` 적용, `default_transcriber`의 고르기(가짜 import·가짜 CUDA 개수), `video_encoder`의 고르기(가짜 `subprocess.run`: 목록에 nvenc 있음 + 시험 실패 → libx264)를 시험한다. `worker/tests/test_overlays.py`의 인코더 단언에 `h264_nvenc`를 더한다.

### 7.2 내일 GPU PC

1. `nvidia-smi`, `ffmpeg -encoders | grep nvenc`, 3.1의 시험 인코딩 명령.
2. `python -c` 한 줄로 `ctranslate2.get_cuda_device_count()`와 turbo float16 모델 올리기(cuDNN 경로 확인).
3. `python -m runner.local samples/myMw9XIPGTc.mp4 --out out/gpu-myMw`로 네 단계를 돌리고 `report.json`의 단계별 시간을 맥 기록(`docs/review-verification/worker-mac-pipeline.md`)과 비교. 같은 영상 7.1 일치 CER도 다시 잰다.
4. 10분 영상 성능(planA 11장): 전체 15분 이내, 최대 VRAM은 `nvidia-smi --query-gpu=memory.used --format=csv -lms 500`을 따로 띄워 최댓값을 기록.
5. 운영 API 204(planA 9장 1단계): systemd로 띄우고 `journalctl -u cutpick-worker -f`에서 claim 204 대기를 확인. 이어서 실제 업로드 한 건이 analyze·render를 GPU 작업자에서 끝내는지 본다.
6. CPU 줄 확인: 같은 PC에서 `CUTPICK_STT_BACKEND=faster`와 `CUDA_VISIBLE_DEVICES=`(빈 값)로 analyze가 CPU int8로 도는지, 인코더가 libx264로 가는지(시험 인코딩 실패 경로).

## 8. 사용자가 정할 것

1. **GPU PC 운영체제**: Ubuntu 24.04 직접 설치 / Windows + WSL2. 추천: Ubuntu 직접. systemd·NVENC·드라이버가 한 겹 적다. WSL2라면 `/etc/wsl.conf`에 systemd를 켜고 Windows가 잠들지 않게 둬야 한다.
2. **실행 방식**: A systemd / B Docker. 추천: A로 1단계를 끝내고 B는 클라우드 대체를 볼 때.
3. **CPU 대체 모델**: small int8 / large-v3-turbo int8. 추천: 7.1 측정 뒤 정하되 기본은 planA대로 small int8. turbo와 일치 CER 차이가 10%p를 넘으면 turbo. → 측정 결과 turbo int8(2.1).
4. **설치·받기 승인 범위**: (가) 맥 venv에 `requirements-cpu.txt`, small·turbo CTranslate2 가중치(약 0.5GB + 1.6GB) (나) GPU PC에 `requirements-gpu.txt`, ffmpeg 8 정적 빌드. 추천: 둘 다 승인. (가)가 없으면 오늘 7.1을 못 한다.
