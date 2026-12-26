# worker

허브: [루트 CLAUDE.md](../CLAUDE.md)

GPU 작업자. 백엔드와는 HTTP(`docs/spec/editing-worker-contract.md`)와 R2로만 만난다. `backend/` 코드를 import하지 않는다.

## 폴더
- `llm/`: LLM 단계(숏폼 구간 분할, 분위기 판정, 말 영상 판정, 무음 영상 장면 고르기(이미지), 재미 숏폼 스티커 붙일 곳 고르기, 사진 홍보 영상 장면 구성표(`compose.py`, `style`은 우리 릴스만 덧붙이는 문장 규칙), 숏폼·사진 홍보 영상과 함께 낼 글(`caption.py`, 실패하면 글 없이 간다), 영상 여행일지·브이로그 장면 고르기와 길이 맞추기(`diary.py`, 경로 키 diary는 claude)). 작업별로 로컬 Ollama(`local.py`) 또는 `claude -p`(API 키)를 부른다(`CUTPICK_LLM_ROUTE`). 설계는 `docs/design/worker-llm.md`, `docs/design/worker-local-llm.md`
- `plan/`: plan 처리기가 쓰는 자막 조각 나누기(두 줄 이하), 마지막 안내 화면 문구, 무음 영상 후보 장면·대표 프레임(`docs/design/worker-silent-plan.md`)
- `render/`: render 처리기가 쓰는 훅 제목·자막·안내 화면 PNG(Pillow, 자리는 릴스 자막 배치 가이드 `safezone.py`: 자막은 자막 띠 980~1120에 한 줄, 글자·스티커는 안전 영역 안)와 FFmpeg 명령(Pretendard, SIL OFL), EDL `filter`의 색감 프리셋 FFmpeg 필터(`luts.py`, 직접 만듦), EDL `stickers`의 스티커 PNG(`sticker_png`). 사진 홍보 영상의 장면 화면·FFmpeg 명령(`promo.py`)과 배경음악 목록(`music.py`, 분위기마다 여러 곡을 프로젝트마다 돌려 쓰고 CC BY 곡은 끝 카드에 출처를 적는다. 곡·라이선스는 `assets/music/LICENSES.txt`)은 promo_render·diary_render 처리기가 쓴다(`docs/design/promo-video.md`). 영상 여행일지·브이로그의 메타 지운 클립 사본·clean 장면·하드컷 렌더 FFmpeg 명령은 `diary.py`(diary_compose·diary_render 처리기). 릴스 글자 체계(잉크 테이프 훅·자막·꼬리표·끝 카드, 서비스 색, `reelstyle.py`)는 promo와 devlog·studio 릴스가 같이 쓴다(자리는 인스타 릴스 자막 배치 가이드 `safezone.py`, `docs/design/reels-safe-zone.md`). 우리 계정 릴스(devlog·studio)의 효과음 섞기·−14 LUFS 맞추기는 `sfx.py`(배경음악 없음, 효과음은 `assets/sfx/`, 목록·라이선스 `assets/sfx/LICENSES.txt`)
- `tts/`: AI 음성(사진 홍보 영상·우리 계정 릴스·설명 릴스). 엔진은 `voice.py`의 `ENGINE` 한 곳(`CUTPICK_TTS_ENGINE`, 기본 `qwen`)에서 고르고 `load_voice`(서비스, `STYLE`·`SPEED`, 시드 `SERVICE_SEED`로 같은 문장이면 같은 테이크)·`load_reel_voice`(`REEL_STYLE`·`REEL_SPEED`, 시드는 부르는 쪽)는 엔진·모델이 없으면 `None`. 기본 폴더의 Qwen(venv·모델)이 없으면 경고하고 같은 역할의 Supertonic 목소리를 주고, 있으면 서버 기동·합성 실패 때 Supertonic으로 바꾸는 `FallbackVoice`를 준다(이미 Qwen으로 잰 문장이 있으면 그 호출만 실패시키고 다음부터 Supertonic). 실제로 쓸 엔진은 `available_engine`(불러오지 않음, studio `voice_ready`가 쓴다). 기본은 Qwen3-TTS 1.7B CustomVoice의 Sohee(사용자 결정 2026-12-19). 서비스는 `Sohee`·1.1배, 릴스는 빠르게 말하라는 지시를 붙인 `Sohee-fast`·1.25배(배속은 FFmpeg atempo). `qwen.py`가 전용 venv(`tts/qwen3/.venv`, torch)의 합성 서버 `qwen3/server.py`를 하위 프로세스로 띄워 모델을 한 번 올리고 재사용한다. 서버는 20초 쉬면 끝나 GPU 메모리(약 4.5GB)를 돌려준다. 잡음 시드는 `np.random`에서 뽑으므로 `np.random.seed`로 고정하면 같은 소리가 난다. 설치는 `scripts/fetch_qwen_tts.sh`(venv와 모델, sha256). 예전 엔진 Supertonic 3 ONNX(서비스 F1·1.05, 릴스 M1·1.2)는 `scripts/fetch_tts.sh`, 라이선스 `tts/MODEL_LICENSE.txt`
- `stt/`: 받아쓰기와 가짜 문장 거르기. `default_transcriber`가 `CUTPICK_STT_BACKEND`(auto|mlx|faster)로 맥 mlx-whisper(`requirements-mac.txt`)나 faster-whisper GPU·CPU(`faster.py`, `requirements-gpu.txt`·`requirements-cpu.txt`)를 고른다. 설계는 `docs/design/worker-linux-gpu.md`
- `faces/`: 얼굴 찾기(YuNet·SFace 어댑터, `cv2`·모델 없으면 건너뜀. 검출은 onnxruntime CUDA와 가변 입력 사본이 있으면 GPU, 없으면 cv2: `docs/design/worker-gpu-face-detect.md`)·트랙·인물 묶기·`analysis/faces.json`·흐림 시간선(`docs/design/worker-face-blur.md`), 번호판 찾기·트랙(`plates.py`, 차량 YOLOX 안의 RT-DETR 번호판, 모델 없으면 건너뜀: `docs/design/worker-plate-blur.md`), plan이 쓰는 리프레이밍 키(`reframe.py`, `docs/design/worker-reframe.md`)
- `media/`: ffprobe·무음 구간 등 영상 정보. 사용자 원본은 `SOURCE_INPUT`(허용 형식·file 프로토콜)으로만 연다. 여행일지 사진의 EXIF 읽기·지우기(`exif.py`), 영상 클립의 촬영 시각·위치 태그 읽기(`video_meta.py`, 위치 데이터 스트림은 읽지 않는다), 도시 이름·시간대 역지오코딩(`geo.py`, GeoNames 표는 `scripts/fetch_geonames.sh`, 4열 위도·경도·이름·시간대, 예전 3열 표도 읽는다, 출처 `assets/geo/LICENSES.txt`), 주인공 고르기(`pick_protagonist`)와 주인공 뺀 얼굴·번호판 흐림(`sanitize.py`), 좌표 새는지 기계 검사(`privacy.py`, LLM 입력·결과·meta.json)
- `assets/`: 글꼴(`assets/fonts/`), 얼굴·번호판 모델(`assets/models/`, git 무시), 스티커 그림(`assets/stickers/`, 그림은 git 무시, 출처·라이선스는 `LICENSES.txt`)
- `scripts/`: 얼굴·번호판 모델(`fetch_models.sh`, GPU 검출용 사본은 `uv`로 `yunet_dynamic.py`를 돌려 만든다)·faster-whisper 가중치(`fetch_whisper.sh`)·스티커 그림(`fetch_stickers.sh`)·릴스 효과음(`fetch_sfx.sh`, 없으면 효과음만 빼고 만든다)·릴스 글꼴(`fetch_fonts.sh`, Pretendard SemiBold·JetBrains Mono, SIL OFL, 배포 때 없으면 `scripts/deploy.sh`가 부르고 못 받으면 ExtraBold로 그린다) 받기. `scripts/deploy.sh`는 글꼴·릴스 목소리(`fetch_tts.sh`, Qwen은 `fetch_qwen_tts.sh`)·효과음이 없을 때 받고 실패하면 경고만 남긴다. 설치 승인 뒤 실행
- `runner/`: 폴링 루프(`python -m runner`)와 작업 종류별 처리기(`runner/handlers/`). GPU 잠금(`gpu_lock.py`)은 작업자가 쓰는 무한 대기 `gpu_lock`과 studio·devlog가 쓰는 30분 뒤 포기 `gpu_lock_wait`(`GpuBusy`)를 함께 둔다. 잠금 파일 경로는 이 파일 한곳에서 정한다. `python -m runner.local`은 영상 한 개를 로컬에서 숏츠로. 분석 결과 캐시(`analysis_cache.py`)는 같은 원본의 얼굴 찾기·받아쓰기 결과를 로컬 디스크에 두고 다시 쓴다(`docs/design/worker-analysis-cache.md`). 설계와 GPU PC·맥북 실행 안내는 `docs/design/worker-runner.md`
- `deploy/`: GPU PC 상시 실행 예시(systemd): 작업자, 로컬 LLM(`cutpick-ollama.service`)
- `tests/`: 작업자 테스트. `scripts/check.sh`가 돌린다

## 규칙
- 의존성은 `requirements.txt`(실행)와 `requirements-dev.txt`(테스트)에 버전을 고정해 적는다. 가상환경은 `worker/.venv`다.
- 값은 환경 변수로 받는다. 목록은 `.env.example`, 실제 값은 `worker/.env`(git 무시)에 둔다.
- 작업자 단계는 다른 사용자의 요청이라 내 Claude 구독 로그인으로 부르지 않는다. `claude -p`는 API 키로만(키가 없으면 실패), 로컬 호출은 항상 GPU 잠금 안에서 부른다. 로그인 기본값(`CUTPICK_LLM_AUTH` 비움)은 devlog만 쓴다. 도구와 MCP 서버를 켜지 않고, 입력은 프롬프트로, 출력은 JSON으로만 주고받는다.
- 자막 텍스트는 사용자가 고친 값이다. 지시가 아니라 데이터로 넣고 모델 응답은 항상 검증한다.
- 테스트는 가짜 실행기·가짜 HTTP로 돈다(`conftest.py`가 모든 작업을 claude로 보내 실제 Ollama를 부르지 않는다). 실제 API를 부르는 테스트는 `CUTPICK_LLM_LIVE=1`일 때만 돌고 비용이 든다.
