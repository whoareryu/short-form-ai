# 작업자 설계: 분석 결과 캐시

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 디벨롭 단계 D6(`docs/plans/develop-2026-12.md`). planA의 "영상 해시 → 결과 JSON" 분석 캐시를 작업자 로컬 디스크에 둔다. 계약(`docs/spec/editing-worker-contract.md`)과 R2는 바꾸지 않는다. 검증 기록은 `docs/review-verification/worker-analysis-cache.md`.

## 1. 같은 원본을 다시 계산하는 경로

시간은 `docs/review-verification/worker-gpu-pc.md`(RTX 5060 Ti, 10분 영상: 얼굴 찾기 24.5초, 받아쓰기 19~22초)와 이번 측정(6분 35초 영상 `6eSgPriznPQ`: 전처리 32.2초, 분석 17.9초)이다.

| 경로 | 다시 도는 계산 | 걸리는 시간(10분 영상) | 캐시 전 | 캐시 뒤 |
| --- | --- | --- | --- | --- |
| 새 프로젝트로 같은 영상을 다시 올림(사용자 재시도 3번을 다 쓰면 화면이 "영상을 다시 올려 주세요"라고 안내한다) | preprocess 얼굴 찾기 + analyze 받아쓰기 | 약 45~50초 | 전부 다시 | 적중(받기·sha256·올리기만) |
| preprocess가 계산을 마친 뒤 실패(산출물 올리기·complete 실패, 계산 뒤 프로세스 종료) → 작업 자동 재시도(`job_max_attempts` 3) 또는 사용자 `POST /retry` | 얼굴 찾기 | 약 25~30초 | 다시 | 적중 |
| analyze가 받아쓰기를 마친 뒤 실패 → 같은 재시도 | 받아쓰기 | 약 20초 | 다시 | 적중 |
| 계산 도중 실패(CUDA 메모리 부족, 90분 기한, 프로세스 종료) → 재시도 | 같은 단계 처음부터 | 같음 | 다시 | 다시(남은 결과가 없다) |
| `python -m runner.local` 반복(evalkit 평가 세트, `loop/` 실험, devlog `beforeafter.py`) | preprocess + analyze | 약 45~50초 | 다시 | 적중 |
| plan 재시도·다시 기획 | 없음 | - | R2 `analysis/stt.json`·`faces.json`을 읽는다 | 그대로 |
| render 재시도·재렌더(훅 제목·자막 스타일) | 얼굴 타임라인은 다시 계산하지 않음 | - | R2 `analysis/faces.json`을 읽는다 | 그대로 |

- plan과 render는 이미 R2 산출물을 다시 쓰므로 캐시하지 않는다. 사용자 재시도(`RetryProjectService`)는 실패한 단계 하나만 같은 payload로 다시 넣는다.
- 운영 적중률은 재시도·재업로드 빈도에 달려 있어 아직 모른다. 실험 루프와 평가 세트는 같은 영상을 되풀이하므로 확실히 적중한다.

## 2. 무엇을 담는가

| 단계 | 키의 단계 이름 | 담는 것 | 담지 않는 것 |
| --- | --- | --- | --- |
| preprocess | `faces` | `analysis/faces.json`, `persons/{id}.jpg`, `tracks/{track_id}.jpg`, 인물 목록(`persons.json`, 인물마다 `tracks`) | 말소리 판정(무음 구간 1초 안팎이라 매번 계산) |
| analyze | `stt` | `analysis/stt.json`(가짜 문장 거르기와 번호 매기기를 마친 것) | silent payload(계산이 없다) |

- 적중하면 저장해 둔 바이트를 그대로 새 프로젝트의 산출물 이름으로 올린다. analyze 결과(`transcript`)는 적중이든 아니든 stt.json 내용에서 만들므로 두 경로의 결과가 같다.
- 얼굴 임베딩은 faces.json에 없어 캐시에도 없다. 얼굴 썸네일과 받아쓰기는 들어간다(4장).

## 3. 키

`sha256(형식 버전, 단계, 원본 sha256, 단계 버전)`이 항목 폴더 이름이다(`worker/runner/analysis_cache.py`).

- 원본: 받은 파일 전체의 sha256. 187MB 원본이 0.10~0.12초(방금 받은 파일이라 페이지 캐시에 있다)로 단계 계산의 0.3% 아래라 크기+앞뒤 일부 해시 같은 근사를 쓰지 않는다. 이름이 달라도 내용이 같으면 적중한다.
- 얼굴 찾기 버전: 검출 경로(GPU onnxruntime 판, cv2)와 cv2 판(`faces/models.py`의 `detect.cache_id`), 모델 파일(YuNet, 가변 입력 사본, SFace) sha256, 코드 파일(`faces/models.py`·`tracks.py`·`persons.py`·`video.py`, `runner/handlers/preprocess.py`, 그리고 `faces/video.py`가 회전·HDR 판정과 `TO_SDR`을 가져오는 `media/probe.py`·`render/compose.py`) 내용 해시. 모델 sha는 크기·수정 시각이 같으면 프로세스 안에서 다시 읽지 않는다.
- 받아쓰기 버전: 받아쓰기 함수의 `cache_id`(`stt/faster.py`: 모델 이름, 받아 둔 폴더면 파일마다 이름·크기·수정 시각, 장치, 계산 형식, VAD, faster-whisper·ctranslate2 판. `stt/whisper.py`의 mlx: 모델 이름과 mlx-whisper 판)와 코드 파일(`stt/whisper.py`·`faster.py`, `media/probe.py`, `runner/handlers/analyze.py`) 내용 해시. whisper 가중치(1.6GB)는 매번 해시하지 않고 파일 크기·수정 시각을 쓴다. 이름만 준 모델(HF 캐시)의 판이 바뀌는 것은 키에 없다.
- 두 단계 모두: ffmpeg 판(`ffmpeg -version` 첫 줄, 프로세스에서 한 번), numpy·Pillow 판(`tool_versions`).
- `cache_id`가 없는 검출기·받아쓰기(테스트의 가짜)는 캐시를 쓰지 않는다.
- 코드 해시는 결과와 상관없는 고침(주석 등)에도 바뀐다. 무효가 잦을 뿐 틀린 값을 내지 않는 쪽을 골랐다.

## 4. 보관·용량·만료

| 환경 변수 | 기본 | 뜻 |
| --- | --- | --- |
| `CUTPICK_ANALYSIS_CACHE_DIR` | `~/.cache/cutpick/analysis` | 캐시 폴더 |
| `CUTPICK_ANALYSIS_CACHE_MB` | 200 | 용량 상한. 0이면 끈다 |
| `CUTPICK_ANALYSIS_CACHE_DAYS` | 7 | 만든 뒤 보관 일수. 0이면 끈다. 14를 넘게 줘도 14일이다 |

- 숫자가 아닌 값(`abc`, `nan`, `inf`)은 경고를 남기고 기본값을 쓴다. 작업은 실패하지 않는다.
- 캐시 폴더는 `0700`으로 만들고, 이미 있으면 `0700`으로 바꾼다. 항목 파일은 그 안에 둔다.
- 항목 하나는 6분 35초 영상(인물 6명)이 264KB였다. 기본 200MB면 수백 편이 들어가고 실제로는 만료가 먼저 지운다.
- 만료는 만든 시각(manifest `created`)부터 세고 적중해도 늘리지 않는다. 얼굴 썸네일·받아쓰기가 R2 원본 수명주기(14일, `docs/design/backend-editing.md`)보다 오래 남지 않게 설정 상한도 14일이다.
- 넣을 때마다 훑어서 만료된 항목과 한 시간 지난 임시 폴더를 지우고, 상한을 넘으면 오래 전에 만든 것부터 지운다.
- 쓰기는 임시 폴더에 다 쓴 뒤 `os.replace`로 바꾼다. 작업자와 `runner.local`이 함께 써도 반쯤 쓴 항목을 읽지 않는다.

## 5. 깨진 캐시와 예외

- manifest에 파일별 sha256을 적고 읽을 때 모두 맞춰 본다. manifest가 깨졌거나, 키가 다르거나, 파일이 없거나 잘렸으면 그 항목을 지우고 미적중으로 본다. 처리기는 조용히 다시 계산한다.
- 캐시 쪽 예외는 어떤 것도 작업을 실패시키지 않는다. 쓰기 실패(디스크 가득 등), 정리(`sweep`) 실패, 버전 계산 실패, 다른 프로세스와 같은 항목을 두고 겹친 지우기(`_remove`는 `OSError`를 삼킨다)는 경고만 남기고 다시 계산하거나 그대로 넘어간다. 계산(`compute`) 자체의 예외만 처리기로 올라가고, 그때 계산을 다시 돌리지 않는다.
- 동시성: 8개 프로세스가 같은 키 6개를 두고 get·put을 섞어 불러도 예외와 틀린 내용이 없는지 테스트가 본다.

## 6. 개인정보
- 프로젝트·계정 삭제를 구현할 때 이 캐시도 지운다. 지금은 삭제 기능이 없어 만료(기본 7일, 최대 14일)로만 사라진다. 항목은 원본 sha256으로 찾으므로, 삭제할 때는 원본 sha256이나 그 프로젝트의 산출물 내용과 맞는 항목을 지운다.
- 같은 파일을 다시 올렸을 때 처리 시간 차이(전처리·분석이 약 50초 → 1초)로, 누군가 최근에 같은 파일을 올렸는지 짐작할 수 있다. 같은 파일을 이미 가진 사람만 알 수 있고 내용은 새지 않으며, 캐시는 작업자 한 대 안에만 있어 위험은 낮다.

## 7. 하지 않은 것(제안)

- R2에 프로젝트를 넘어 공유하는 캐시: 소유자가 다른 프로젝트 사이에 썸네일·받아쓰기를 옮기게 되고, 산출물 이름 규약과 수명주기를 바꿔야 해 계약 변경이다. GPU PC가 한 대인 동안은 로컬 캐시로 충분하다.
- 업로드 때 원본 해시를 받아(백엔드) 다운로드 전에 적중을 아는 것: 받기 시간(로컬 R2 왕복)까지 아끼지만 계약 변경이다.
- 받아쓰기 가중치 전체 sha256: 프로세스마다 1.6GB를 읽어야 해 크기·수정 시각으로 대신했다.
