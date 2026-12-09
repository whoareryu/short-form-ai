# 작업자 얼굴 찾기·인물 목록·얼굴 흐림 (맥북)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: Claude 결정으로 진행 (2026-12-10 밤, 사용자가 "알아서 진행, 아침에 고칠 것 말함"으로 맡김). 고칠 점은 사용자가 말하면 고친다.

## 1. 왜와 범위
일반인이 찍힌 브이로그를 올릴 수 있으려면 주인공이 아닌 얼굴을 흐려야 한다(planA 9장 3·5단계). 지금 preprocess는 인물을 빈 목록으로 보내고 render는 흐리지 않는다(`docs/design/worker-mac-pipeline.md` 1장의 범위 밖 항목).

- 한다: 얼굴 찾기·이어 붙이기(트랙)·같은 사람 묶기 → 인물 목록과 썸네일, 주인공이 아닌 얼굴 흐림.
- 하지 않는다: 번호판, 주인공 따라가는 크롭, 인물 나누기 UI(합치기는 이미 주인공 선택에서 여러 id로 된다).
- 바꾸지 않는다: 백엔드·화면·작업자 계약. 계약에 이미 있는 `persons[{person_id, thumbnail_name}]`, `persons/{person_id}.jpg`, render payload의 `protagonist_person_ids`·`blur_enabled`를 채운다.

## 2. 모델 (Claude 결정)
| 쓰임 | 모델 | 라이선스 | 크기 |
| --- | --- | --- | --- |
| 얼굴 찾기 | OpenCV YuNet `face_detection_yunet_2023mar.onnx` | MIT | 0.2MB |
| 같은 사람 판정(임베딩) | OpenCV SFace `face_recognition_sface_2021dec.onnx` | Apache 2.0 | 37MB |

- planA가 적은 InsightFace는 가중치가 비상업 라이선스라 고르지 않았다. YuNet·SFace는 `opencv-python-headless` 하나로 CPU에서 돌고 맥북에서 충분히 빠르다.
- 모델 파일은 `opencv/opencv_zoo` 저장소에서 받아 `worker/assets/models/`(git 무시)에 두고 sha256을 확인한다. 받는 스크립트는 `worker/scripts/fetch_models.sh`.
- **설치 전(지금)**: `cv2`나 모델 파일이 없으면 얼굴 찾기를 건너뛰고 지금처럼 인물 없음으로 간다. 설치는 사용자 승인 뒤에 한다.

## 3. preprocess
1. ffmpeg로 원본을 초당 5장, 긴 변 1280 이하로 줄여 RGB로 읽는다(회전 적용, HDR은 렌더와 같은 SDR 변환).
2. YuNet으로 얼굴을 찾는다. 점수 0.6 이상.
3. 트랙: 이웃 표본끼리 IoU 0.3 이상이면 같은 트랙(탐욕 매칭). 2표본(0.4초)까지 놓쳐도 이어 붙인다.
4. 트랙 임베딩: 짧은 변 40px 이상이고 점수가 높은 얼굴 최대 5개를 SFace로 뽑아 평균, 정규화.
5. 인물 묶기: 트랙 임베딩끼리 평균 연결 병합, 코사인 유사도 0.4 이상이면 합친다(SFace 같은 사람 기준 0.363보다 조금 엄격).
6. 인물 목록: 화면에 1초 이상 나온 묶음만, 나온 시간 긴 순서로 최대 20명. `person_id`는 `p1`, `p2`…
7. 썸네일: 그 인물의 가장 큰 얼굴을 여백 40%로 잘라 256px JPEG(Pillow)로 `persons/{person_id}.jpg`에 올린다.
8. `analysis/faces.json`을 올린다. 인물 목록에 들지 못한 트랙(짧거나 작은 얼굴)은 `person_id: null`이고 **늘 흐린다**(확실하지 않으면 흐린다).

```json
{"version": 1, "sample_fps": 5,
 "tracks": [{"track_id": "t1", "person_id": "p1", "boxes": [[0.0, 0.41, 0.22, 0.12, 0.2]]}]}
```
`boxes`는 `[초, x, y, w, h]`, 좌표는 회전 적용 화면 기준 0~1 비율.

## 4. render
- 흐릴 트랙: `blur_enabled`가 참이고 `person_id`가 `protagonist_person_ids`에 없는 트랙(null 포함). `faces.json`이 없거나 흐릴 트랙이 숏폼 구간에 없으면 지금 명령 그대로.
- 흐림 안정화: 상자를 사방 25% 키우고, 표본 사이는 선형 보간, 트랙 앞뒤로 0.3초 더 유지(깜빡여 얼굴이 드러나지 않게).
- 출력 프레임 → 원본 시각: 컷마다 render의 trim처럼 밀리초로 반올림한 `start ≤ k/fps < end`인 원본 프레임 k를 세어 잇는다. 컷 길이를 `end - start`로 세면 컷이 많을 때 프레임 경계만큼씩 시각이 밀린다.
- 흐릴 것이 있으면 두 단계로 만든다.
  1. ffmpeg: 컷 잇기(+HDR 변환) → 앞 화면 크기로 정규화(세로 원본은 1080×1920로 자름, 가로 원본은 폭 1080) → raw RGB로 내보냄
  2. Python: 프레임마다 그 시각 상자를 가우시안 흐림(반경 = 상자 폭/4 이상)
  3. ffmpeg: 흐린 프레임 + 원본 오디오 컷 → 지금과 같은 흐린 배경·덧씌우기·인코딩. 배경도 흐린 프레임에서 만들어 얼굴이 배경에 남지 않는다.

## 5. 의존성
- `requirements.txt`: `numpy`(이미 맥 가상환경에 있음, CI용으로 고정). `opencv-python-headless`는 사용자 승인 뒤 `requirements-mac.txt`에 넣는다.
- 테스트: 트랙·묶기·상자 보간·흐림 합성은 가짜 검출기로 돈다(cv2 없이). 실제 모델 테스트는 모델이 있을 때만 돈다.

## 6. 확인 기준(설치 뒤)
- 두 사람 이상 나오는 영상 1개로 인물 목록이 실제 인원의 1.5배 이하, 주인공이 한 묶음.
- 주인공만 고른 숏폼에서 다른 얼굴이 흐려지고, 흐림 없이 3프레임 넘게 드러나는 곳이 없다(눈으로 1초 간격 확인).
- 10분 영상 preprocess가 맥북에서 3분 안.
