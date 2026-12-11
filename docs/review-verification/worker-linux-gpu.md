# 리눅스 GPU·CPU 작업자 검증 기록

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-11 · 대상: `worker/stt/faster.py`, `worker/stt/whisper.py`의 `default_transcriber`, `worker/render/compose.py`의 `video_encoder` · 설계: `docs/design/worker-linux-gpu.md`
> 이 문서에는 실제로 실행한 검증과 그 결과만 적었다. GPU PC에서 할 일(설계 7.2)은 아직 하지 않았다.

## 1. 설치와 받기 (맥북, Apple M5, 메모리 24GB, CPU 10개)

- `uv pip install --python worker/.venv/bin/python faster-whisper`(venv에 pip가 없다): faster-whisper 1.2.1, ctranslate2 4.9.2, av 19.0.2, tokenizers 0.23.3이 깔렸다.
- av 19.0.2에서는 실제 받아쓰기가 `TypeError: open() got an unexpected keyword argument 'metadata_errors'`로 깨졌다(faster-whisper 1.2.1의 오디오 읽기). av 18.0.0, 17.0.0, 16.0.1은 이 인자를 받는다. 18.0.0으로 내려 고쳤고 `worker/requirements-cpu.txt`에 고정했다.
- `worker/requirements-gpu.txt`의 cuBLAS·cuDNN 버전은 맥에서 `uv pip compile --python-platform x86_64-manylinux_2_28 --python-version 3.12`로 푼 값이다(`nvidia-cublas-cu12==12.9.3.13`, `nvidia-cudnn-cu12==9.29.0.40`). 실제 설치는 하지 않았다.
- 가중치: Hugging Face API로 파일 목록과 모델 카드 라이선스(둘 다 `mit`)를 확인했다. `mobiuslabsgmbh/faster-whisper-large-v3-turbo`는 `dropbox-dash/faster-whisper-large-v3-turbo`로 307 이동한다. small 4개(464MB), turbo 5개(1.5GB)를 받아 sha256을 `worker/scripts/fetch_whisper.sh`에 고정했다.
- `fetch_whisper.sh`를 다시 실행해 9개 모두 "확인"이 나왔고, `small/config.json`을 지운 뒤 `fetch_whisper.sh small`로 다시 받아 확인까지 통과했다.

## 2. 맥 CPU 받아쓰기 비교 (설계 7.1)

- 같은 wav(`_extract_wav`, 16kHz 모노)에 각 설정을 돌리고 `drop_hallucinations(…, silences(src))`까지 거쳤다. faster는 `faster_transcriber(모델, "cpu", "int8", vad_filter=…)`, `cpu_threads`는 기본값. mlx는 지금 코드의 `mlx_transcriber()`를 같은 날 다시 돌렸다.
- 시간은 모델을 올린 뒤(1초 소리로 한 번 불러 둔 뒤) 받아쓰기만 잰 것이다. 설정을 하나씩 차례로 돌렸지만 같은 맥에서 다른 작업이 함께 돌았을 수 있다.
- 기준값은 기존 mlx 결과 `worker/out/<id>/artifacts/analysis/stt.json`. CER은 `_normalize`(공백·문장 부호 제거, 소문자)한 전체 글을 이어 붙여 편집 거리로 쟀다(일치도이지 정답 대비 오류율이 아니다). 결과 파일은 `worker/out/linux-gpu-cpu/`.

### 2.1 말하는 영상 세 개

| 설정 | 처리 시간 6eSg / RUdr / myMw (초) | 실시간 배수(5개 합) | 문장 수 (기준 102 / 257 / 188) | 일치 CER | 합산 CER | 문장 시작 차이 중앙값 |
| --- | --- | --- | --- | --- | --- | --- |
| mlx(오늘 다시) | 22.7 / 32.5 / 36.5 | 10.9배 | 102 / 256 / 191 | 0.0% / 0.3% / 15.2% | 5.4% | 0 / 0 / 130ms |
| small int8, VAD 켬 | 61.3 / 102.4 / 76.5 | 9.3배 | 99 / 237 / 170 | 10.0% / 12.4% / 30.7% | 18.2% | 200 / 110 / 260ms |
| small int8, VAD 끔 | 62.8 / 127.9 / 129.0 | 5.0배 | 106 / 269 / 192 | 10.3% / 12.2% / 29.0% | 17.6% | 100 / 120 / 320ms |
| turbo int8, VAD 켬 | 102.8 / 170.1 / 146.4 | 5.3배 | 103 / 234 / 177 | 6.9% / 5.6% / 17.3% | 10.0% | 100 / 40 / 60ms |
| turbo int8, VAD 끔 | 116.9 / 173.5 / 180.3 | 3.5배 | 98 / 234 / 185 | 4.6% / 4.0% / 17.0% | 8.7% | 20 / 20 / 140ms |

- 영상 길이: 6eSg 395초, RUdr 586초, myMw 604초.
- 문장 시작 차이는 faster 문장마다 가장 가까운 기준 문장 시작과의 차이다(문장 나누기가 달라 짝을 맞추지 않았다).
- 오늘 mlx를 기준으로 다시 재도 비슷했다: small VAD 켬 합산 17.7%, turbo VAD 켬 10.5%, turbo VAD 끔 9.1%.
- `myMw9XIPGTc`는 mlx끼리도 15.2% 달라 이 영상의 일치 CER은 기준 자체가 흔들린다.
- 단어 타임스탬프: VAD 켬은 small·turbo 모두 어긋난 단어 0개(모든 단어가 `start ≤ end`이고 자기 문장 구간 ±10ms 안). VAD 끔은 small 2 / 2 / 19개, turbo 0 / 6 / 14개, mlx(오늘)는 1 / 5 / 15개가 어긋났다.
- 최대 메모리(`/usr/bin/time -l`, 6eSg 한 개): small int8 1.5GB(51.8초), turbo int8 2.4GB(108.4초).

### 2.2 무음 영상 두 개 (남는 문장 수, 0이어야 한다)

| 설정 | silent-barcelona | silent-camping |
| --- | --- | --- |
| mlx(오늘 다시) | 5 (영어 가사) | 11 ("넣고" 되풀이, 처리 111.5초) |
| small int8, VAD 켬 | 1 ("I think something new") | 0 |
| small int8, VAD 끔 | 9 | 16 |
| turbo int8, VAD 켬 | 1 | 0 |
| turbo int8, VAD 끔 | 5 | 10 |

### 2.3 설계 7.1 통과 제안과 비교

- turbo int8 VAD 켬: 일치 CER 10% 이하는 6eSg·RUdr 통과, myMw(17.3%) 넘음(합산 10.0%). 문장 수 ±30% 안 통과. 시작 차이 200ms 이하 통과. 무음 0문장은 barcelona 1문장으로 넘음.
- small int8 VAD 켬: 20% 이하는 myMw(30.7%) 넘음(합산 18.2%). 시작 차이는 myMw(260ms)에서 넘음. 무음은 turbo와 같다.

## 3. 결정

- CPU 기본 모델: large-v3-turbo int8(`worker/stt/faster.py`의 `CPU_MODEL`). small과의 차이가 합산으로는 8.2%p지만 가장 긴 `myMw9XIPGTc`에서 13.4%p로 설계의 10%p 기준을 넘고, small은 myMw에서 시작 시각 차이 200ms 기준도 넘었다(260ms). 대신 드는 값은 시간 1.8배(10분 영상 146초 대 77초)와 메모리 0.9GB다.
- VAD: 설계대로 켠다. 무음 영상의 가짜 문장이 크게 줄고(turbo 15 → 1) 단어 타임스탬프 어긋남이 없어졌다. 말 영상의 일치 CER은 turbo에서 1.3%p 높아졌다(8.7% → 10.0%).

## 4. 코드 테스트

- `worker/tests/test_stt_backend.py`: 가짜 `WhisperModel`로 결과 모양·`drop_non_speech`·모델 한 번 올리기, `auto`/`mlx`/`faster` 고르기, CUDA 개수에 따른 GPU·CPU 줄, 모르는 값 실패, GPU 모델 올리기 실패 시 CPU로 내려가지 않음. 받아 둔 small이 있으면 실제 모델로 440Hz 소리 한 번(없으면 건너뜀).
- `worker/tests/test_video_encoder.py`: 가짜 `subprocess.run`으로 videotoolbox 우선, 목록에 nvenc 있음 + 시험 성공 → `h264_nvenc -preset p4`, 시험 실패 → libx264, 프로세스당 한 번만 잼.

## 5. 아직 확인하지 못한 것

- 실제 NVIDIA GPU에서의 CUDA 모델 올리기, cuBLAS·cuDNN 경로(`LD_LIBRARY_PATH`), NVENC 시험 인코딩, 10분 영상 시간·VRAM(설계 7.2 전부).
- 맥이 아닌 CPU(클라우드·GPU PC의 CPU)에서 turbo int8 시간.
