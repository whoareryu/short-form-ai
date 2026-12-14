# 작업자: 얼굴 검출을 GPU(onnxruntime CUDA)로

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨(2026-12-14, 7장 질문 둘 다 추천 답으로). 구현됨, 측정은 `docs/review-verification/worker-gpu-pc.md`

## 1. 왜
10분 영상(myMw9XIPGTc, 표본 3019장) 전처리의 얼굴 찾기는 PR #6 이후 64초다. 이 중 YuNet 검출이 가장 크다. 장당 14ms(cv2 스레드 8)이고 합치면 약 42초다. 그다음은 프레임 뽑기 약 15초, SFace 임베딩 약 5초다. 측정은 `docs/review-verification/worker-gpu-pc.md`에 있다.

검출만 GPU로 옮기면 장당 약 6ms, 합계 약 18초로 줄어 얼굴 찾기가 64초에서 40초 안팎이 될 것으로 본다. 이 값은 추정이고 구현 뒤 다시 잰다.

## 2. 하지 않는 것
- **검출 해상도 축소.** 긴 변 960은 얼굴 11개를 놓쳤고(261px 얼굴 포함), 640은 21개를 놓쳤다. 놓친 얼굴은 흐림에서 빠지므로 쓰지 않는다.
- **SFace 임베딩과 프레임 뽑기의 GPU 이전.** 합쳐 20초이고 이번 범위 밖이다.
- **cv2 검출 삭제.** 맥과 GPU가 없는 PC는 지금 경로를 그대로 쓴다.

## 3. 지금 구조
- `worker/faces/models.py`의 `load_models()`가 `(detect, embed)`를 돌려준다. 모델 파일이나 cv2가 없으면 `None`이고, 얼굴 찾기를 건너뛴다.
- `detect(RGB 프레임) -> list[Det]`. `Det.extra`는 YuNet 행 15값 전체다. `embed`가 이 값을 `FaceRecognizerSF.alignCrop`에 그대로 넘긴다.
- 쓰는 곳은 `worker/runner/handlers/preprocess.py`, `devlog/privacy.py`, `devlog/beforeafter.py` 세 곳이다. 셋 모두 `Detect` 모양만 본다.

## 4. 방식
`load_models()` 안에서만 검출기를 고른다. 바깥 모양(`Detect`, `Det`, 15값 `extra`)은 바꾸지 않으므로 쓰는 곳 셋과 `embed`는 고치지 않는다.

### 4.1 모델 사본
받은 `face_detection_yunet_2023mar.onnx`는 입력이 `[1,3,640,640]`으로 고정되어 있다. cv2는 `setInputSize`로 크기를 바꾸지만 onnxruntime은 고정 차원을 바꾸지 못한다. 그래서 입력 H·W와 출력의 칸 수 차원을 이름 붙인 가변 차원(`dim_param`, 출력은 stride마다 `N8`·`N16`·`N32`)으로 바꾼 사본 `face_detection_yunet_2023mar_dyn.onnx`를 둔다. 640 입력 기준으로 적힌 중간 모양 정보(`value_info`)는 지운다. 남겨 두면 onnxruntime이 프레임마다 모양 경고를 찍는다. 사본은 입력도 uint8 RGB `[1,H,W,3]`(이름 `image`)로 받고, 앞에 붙인 Cast→Transpose→Gather가 원래 입력(float BGR `[1,3,H,W]`)을 GPU에서 만든다(9장). 가중치는 원본 그대로다. 만드는 코드는 `worker/scripts/yunet_dynamic.py`다.

사본을 만드는 방법은 질문 1이다. 추천은 `worker/scripts/fetch_models.sh`가 원본을 받은 뒤 `uv run --with onnx==1.20.1`로 사본을 만들고 sha256을 고정해 확인하는 방식이다. 작업자 venv에 `onnx`를 넣지 않아도 된다.

### 4.2 검출기 (`OrtYuNet`, `worker/faces/models.py` 안)
OpenCV 5.x `face_detect.cpp`의 규칙을 그대로 옮긴다.

1. **입력.** BGR, 0..255 float32(평균 빼기와 배율 없음), 오른쪽과 아래를 32의 배수까지 0으로 채운 값이다. 1280×720은 1280×736이 된다. CPU는 RGB uint8을 채움 버퍼에 복사만 하고, BGR·float 변환은 사본 앞단이 한다(9장).
2. **세션.** `CUDAExecutionProvider`에 `use_tf32: 0`을 준다. 이 옵션을 켜 두면 cv2와 상자가 최대 6.2px 달라지고, 끄면 같아진다(6장). 속도는 같다.
3. **디코딩.** stride 8·16·32마다 칸 `idx = r*cols + c`(`cols = 채운 너비/stride`)로 계산한다.
   - 점수: `sqrt(clamp(cls,0,1)*clamp(obj,0,1))`. `MIN_SCORE`(0.6) 미만은 버린다.
   - 상자: `cx=(c+b0)*s`, `cy=(r+b1)*s`, `w=exp(b2)*s`, `h=exp(b3)*s`, 왼쪽 위는 `cx-w/2`, `cy-h/2`
   - 눈코입: `(kps + c 또는 r)*s`
   - 행 15값: `x, y, w, h`, 오른눈, 왼눈, 코, 오른입, 왼입, `score`(cv2와 같은 순서)
4. **NMS.** 행이 2개 이상일 때만 `cv2.dnn.NMSBoxes(정수 상자, 점수, 0.6, 0.3, 1.0, 5000)`를 돈다. cv2 생성 기본값(nms 0.3, topK 5000)과 같다.

### 4.3 고르기
질문 2다. 추천은 설정 없이 자동으로 고르는 방식이다. `onnxruntime`에 `CUDAExecutionProvider`가 있고 사본 파일이 있으면 GPU를 쓰고, 아니면 지금 cv2를 쓴다. 검출기를 만들 때 어느 쪽을 골랐는지 로그에 한 줄 남긴다.

### 4.4 운영 환경
`LD_LIBRARY_PATH`에 cublas, cudnn, cu13 경로가 이미 들어 있다(PR #6). 단위 파일은 바꾸지 않는다.

## 5. 확인 기준
| 기준 | 방법 |
| --- | --- |
| 디코딩·NMS가 cv2와 같다 | ORT CPU 공급자로 실제 프레임을 검출해 cv2와 얼굴 수가 같고 값 차이가 0.01 이하인지 확인한다. GPU 없이 도는 테스트로 `scripts/check.sh`에 넣는다. 얼굴이 있는 시험 프레임이 저장소에 없으면 만드는 방법을 구현 때 알린다 |
| GPU가 cv2와 같다 | 10분 영상 표본에서 얼굴 수가 모두 같고, 상자·눈코입 차이가 0.01px 이하, 점수 차이가 0.001 이하다(GPU PC 실기, 검증 기록) |
| 흐림 대상 그대로 | 같은 영상의 `analysis/faces.json` 인물 수와 트랙이 지금과 같다 |
| 빨라졌다 | 10분 영상 얼굴 찾기 전체 시간을 세 번 잰다(지금 64~66초) |
| 대체가 된다 | CUDA 공급자나 사본이 없으면 cv2 경로로 돌고, 테스트가 그 고르기를 확인한다 |
| 운영 | 배포 뒤 첫 전처리 작업 로그에 GPU 검출 줄이 찍힌다 |

## 6. 시제품 측정 (2026-12-14, GPU PC)
myMw9XIPGTc 표본의 10번째 프레임마다 302장, 1280×720으로 쟀다. cv2는 지금 `load_models`와 같은 설정이고, 시제품은 4.2절 그대로다(전후처리 포함).

| 경로 | 장당 | 얼굴 수가 같은 프레임 | 얼굴 수(cv2/시제품) | 최대 차이(상자 / 눈코입 / 점수) |
| --- | --- | --- | --- | --- |
| ORT CUDA, TF32 켬(기본) | 6.0ms | 302/302 | 259/259 | 6.185px / 8.532px / 0.00195 |
| ORT CPU | 13.1ms | 302/302 | 259/259 | 0.000 / 0.000 / 0.00000 |
| ORT CUDA, `use_tf32: 0` | 5.9ms | 302/302 | 259/259 | 0.000 / 0.000 / 0.00000 |

같은 측정에서 cv2는 장당 23.0~24.0ms였다(스레드 기본 16). CPU에서 차이가 0이므로 디코딩과 NMS 옮기기는 맞다. 차이는 GPU의 TF32 연산에서 나왔다.

## 7. 정할 것
1. **모델 사본을 어떻게 얻나**
   - (추천) `fetch_models.sh`가 받은 뒤 `uv run --with onnx==1.20.1`로 사본을 만들고 sha256을 고정한다. 작업자 venv는 그대로다.
   - `onnx`를 `requirements-gpu.txt`에 넣고, 실행 중 메모리에서 바꿔 세션을 만든다. 파일은 늘지 않지만 의존성이 하나 는다.
   - 사본 파일(약 230KB, MIT)을 저장소에 넣는다. 지금은 모델 파일을 git에 넣지 않는 규칙이 있다.
2. **GPU와 cv2를 어떻게 고르나**
   - (추천) 설정 없이 자동으로 고른다(4.3절).
   - `CUTPICK_FACE_DETECT=auto|cv2|ort` 환경 변수를 둔다. 문제가 생기면 재배포 없이 cv2로 돌릴 수 있지만 설정이 하나 는다.

## 8. 위험
- **GPU 메모리.** 모델은 작지만 CUDA 문맥과 cuDNN 작업 공간이 든다. 받아쓰기(faster-whisper)와 같은 프로세스에서 돌므로 구현 때 전처리 중 최대 사용량을 재서 검증 기록에 남긴다.
- **세션 만드는 시간.** `load_models()`는 작업마다 불린다. 세션 생성이 1초를 넘으면 한 번 만들어 두고 다시 쓰는 방식을 구현 때 알린다.
- **onnxruntime 판 올림.** CUDA 라이브러리 경로가 바뀌면 조용히 CPU로 내려간다. 4.3절의 로그로 알아챈다.
- **라이선스.** YuNet은 MIT다(`docs/design/third-party-assets.md`). 사본은 같은 모델에서 모양 표시만 바꾼 것이므로 같은 줄에 사본도 적는다.

## 9. 후속: 입력을 uint8 RGB로, 표본 프레임 미리 읽기 (승인 2026-12-14)
구현 뒤 다시 나눠 보니 10분 영상 얼굴 찾기 40.5초 중 검출이 34초(장당 11.3ms)였다. 그중 GPU 실행은 5.5ms였고, 나머지는 CPU 앞처리였다. RGB→BGR 연속 복사가 2.6ms, float 텐서를 만들고 4배 큰 값을 GPU로 보내는 시간이 들었다. 프레임 기다림은 0.3초뿐이라 디코딩은 병목이 아니었다.

- **사본 입력을 uint8 RGB로.** `worker/scripts/yunet_dynamic.py`가 앞단 노드 3개를 붙인다. `OrtYuNet`은 크기가 같은 동안 채움 버퍼를 다시 쓰고, 크기가 바뀌면 새로 만든다. cv2 경로는 RGB를 받아 안에서 BGR로 바꾼다.
- **표본 프레임 미리 읽기.** `worker/faces/video.py`의 읽기 스레드가 `PREFETCH`(16장)까지 먼저 읽는다. 중간에 멈추면 ffmpeg를 끝내고 큐를 비워 스레드를 정리한다.
- **예전 사본 막기.** 사본 입력 이름이 `image`가 아니면(사본을 다시 만들기 전) 경고를 남기고 cv2를 쓴다. 새 코드가 예전 사본을 만나도 전처리가 실패하지 않는다.
- **하지 않는 것: NVDEC 디코딩.** 디코딩만 잰 시간이 CPU 15.8초, NVDEC 27.9초, NVDEC+`scale_cuda` 15.9초였다. 뒤의 것은 화소가 달라져 트랙이 162개에서 154개로 바뀌었다.

결과(실제 처리기, 세 번): 얼굴 찾기 24.3~24.5초. `faces.json`은 이전 GPU 결과와 바이트까지 같다(`docs/review-verification/worker-gpu-pc.md`).
