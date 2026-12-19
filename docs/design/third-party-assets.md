# 외부 모델·자산 목록 (모델 레지스트리와 라이선스)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

서비스와 개발 일지가 쓰는 남의 모델·폰트·음악·스티커·영상을 한곳에 모은다. 새로 넣을 때는 쓰기 전에 라이선스를 직접 확인하고 이 표에 한 줄을 더한다. 파일 자체는 git에 넣지 않고 받기 스크립트가 sha256을 확인한다. 해시의 원본은 각 스크립트이고 이 문서에는 옮겨 적지 않는다(두 곳이 어긋나지 않게).

## 1. 모델

| 쓰임 | 이름·버전 | 출처 | 라이선스 | 받기·해시 고정 |
| --- | --- | --- | --- | --- |
| 얼굴 찾기 | YuNet `face_detection_yunet_2023mar.onnx` | opencv_zoo | MIT | `worker/scripts/fetch_models.sh` |
| 얼굴 찾기(GPU용 사본) | YuNet 사본 `face_detection_yunet_2023mar_dyn.onnx`(입력을 가변 크기 uint8 RGB로 받는 앞단을 붙임, 가중치 같음) | 위 파일에서 `worker/scripts/yunet_dynamic.py`로 만듦 | MIT | `worker/scripts/fetch_models.sh` |
| 같은 사람 판정 | SFace `face_recognition_sface_2021dec.onnx` | opencv_zoo | Apache 2.0 | `worker/scripts/fetch_models.sh` |
| 번호판 찾기(차량 거르기) | YOLOX-s `object_detection_yolox_2022nov.onnx`(COCO 80종, 차·오토바이·버스·트럭만 씀) | opencv_zoo `models/object_detection_yolox` | Apache 2.0(폴더 README·`LICENSE`, 2026-12-17 확인) | `worker/scripts/fetch_models.sh` |
| 번호판 찾기 | RT-DETRv2 R18 번호판 `plate_rtdetr.onnx`(받은 뒤 이름 `license_plate_rtdetr_v2_r18vd.onnx`), revision `aecb24a78e31cea03f59b83156d55dde84f20d94` | huggingface.co/Topurrra/rtdetr-license-plate-detection-onnx(동의 절차 없음) | Apache 2.0(모델 카드 메타데이터와 "License & attribution" 절, 2026-12-17 확인). 기반 `PekingU/rtdetr_v2_r18vd` Apache 2.0, 학습 데이터 Open Images V7 "Vehicle registration plate"(이미지 CC BY 2.0, 주석 CC BY 4.0) | `worker/scripts/fetch_models.sh` |
| AI 음성(기본, 서비스 홍보 영상·우리 계정 릴스·설명 릴스) | Qwen3-TTS 1.7B CustomVoice(`Qwen3-TTS-12Hz-1.7B-CustomVoice`, 파일 11개, revision `0c0e3051f131929182e2c023b9537f8b1c68adfe`, 화자 Sohee. 사용자 결정 2026-12-19). 실행 패키지 `qwen-tts` 0.1.1(전용 venv `worker/tts/qwen3/.venv`) | huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice | Apache-2.0(모델 카드 "License: apache-2.0", `qwen-tts` 패키지 Apache-2.0, 2026-12-18 확인) | `worker/scripts/fetch_qwen_tts.sh` |
| AI 음성(예전 엔진, `CUTPICK_TTS_ENGINE=supertonic`) | Supertonic 3 (onnx 4개, 설정 2개, 목소리 F1~F5·M1~M5. 서비스 F1, 우리 계정 릴스 M1) | huggingface.co/supertone-oss-archive/supertonic-3 | BigScience Open RAIL-M (사용 제한 조항, 원문 `worker/tts/MODEL_LICENSE.txt`) | `worker/scripts/fetch_tts.sh` |
| 받아쓰기(맥) | `mlx-community/whisper-large-v3-turbo` | Hugging Face(mlx-whisper가 처음 쓸 때 받음) | MIT(OpenAI Whisper 가중치) | 고정 없음. 받은 캐시를 그대로 씀 |
| 받아쓰기(리눅스 GPU, CPU 비교) | faster-whisper `large-v3-turbo`(CTranslate2 변환본, 파일 5개) | huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo(옛 이름 mobiuslabsgmbh/…, 이동 안내로 연결) | MIT(모델 카드) | `worker/scripts/fetch_whisper.sh` |
| 받아쓰기(CPU) | faster-whisper `small`(CTranslate2 변환본, 파일 4개) | huggingface.co/Systran/faster-whisper-small | MIT(모델 카드) | `worker/scripts/fetch_whisper.sh` |
| 음성 구간(VAD) | Silero VAD `silero_vad_v6.onnx`(faster-whisper 패키지 안) | faster-whisper 패키지 | MIT(faster-whisper 패키지) | 패키지 버전 고정(`worker/requirements-cpu.txt`)으로 대신 |
| 가상 상품 사진(개발 일지 계정 시연 릴스만) | FLUX.1-schnell, revision `169573f54945f633efbe126a40a5676b4228363c` (diffusers 형식, transformer·T5를 NF4로 줄여 씀) | huggingface.co/black-forest-labs/FLUX.1-schnell(약관 동의 뒤 받음, 자동 승인) | Apache 2.0(모델 카드) | revision 고정(`devlog/imagegen/gen.py`), Hugging Face 캐시 |
| 이미지→영상 측정(로드맵 1E, studio) | Wan2.2 TI2V-5B, revision `b8fff7315c768468a5333511427288870b2e9635` (diffusers 형식, bf16으로 올려 씀) | huggingface.co/Wan-AI/Wan2.2-TI2V-5B-Diffusers(동의 절차 없음) | Apache 2.0(모델 카드 메타데이터와 "License Agreement" 절, 허브 API `license:apache-2.0`, 2026-12-15 확인). 생성물에 권리를 주장하지 않는다고 적혀 있다. 카드가 가리키는 `LICENSE.txt`는 이 저장소에 없다 | revision 고정(`studio/gen/i2v.py`), Hugging Face 캐시(약 32GiB) |
| 제품 일치도(로드맵 2C `product_fidelity`) | DINOv2 `facebook/dinov2-base`, revision `f9e44c814b77203eaa57a6bdbbd535f21ede1415`(`config.json`·`preprocessor_config.json`·`model.safetensors`만, 346MB) | huggingface.co/facebook/dinov2-base(동의 절차 없음) | Apache 2.0(모델 카드 메타데이터, 허브 API `license:apache-2.0`, 원 저장소 github.com/facebookresearch/dinov2 README "DINOv2 code and model weights are released under the Apache License 2.0"·`LICENSE`, 2026-12-15 확인). 같은 저장소의 XRay-DINO·Cell-DINO 가중치는 비상업 라이선스라 쓰지 않는다 | revision 고정(`harness/checks/variant_check.py` `MODELS`), Hugging Face 캐시 |
| 제품 일치도 보조 기록(`clip_i`) | SigLIP `google/siglip-base-patch16-224`, revision `7fd15f0689c79d79e38b1c2e2e2370a7bf2761ed`(위와 같은 세 파일, 813MB). 이미지 인코더만 쓴다 | huggingface.co/google/siglip-base-patch16-224(동의 절차 없음) | Apache 2.0(모델 카드 메타데이터, 허브 API, 원 저장소 github.com/google-research/big_vision README "released under the Apache2 license"(모델 포함)·`LICENSE`, 2026-12-15 확인) | revision 고정(`harness/checks/variant_check.py` `MODELS`), Hugging Face 캐시 |
| 배경 제거(2B 변형 장면의 제품 잘라내기, 2C 보정 세트, `variant_check` 색 비교의 제품 마스크) | BiRefNet `BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx`(224,005,088바이트, 입력 1024×1024) | github.com/ZhengPeng7/BiRefNet 릴리스 `v1`(저장소가 올린 ONNX 변환본, 주소 `https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx`) | MIT(저장소 `LICENSE`, README 배지, 2026-12-15 확인. GitHub API `license.spdx_id`=MIT, 2026-12-17 다시 확인) | sha256 고정(`studio/gen/matte.py`), 파일은 git 밖 `studio/data/models/`. `studio/scripts/fetch_matte.sh`로 받고 `scripts/deploy.sh`가 없을 때만 부른다(2026-12-17) |
| 구간 고르기·대본·장면 구성 | Claude(`claude -p`) | Anthropic | 서비스 이용 약관(모델 파일 없음) | 해당 없음 |

- InsightFace는 가중치가 비상업 라이선스라 쓰지 않는다(`docs/design/worker-face-blur.md` 2장).
- CLIP(`openai/clip-vit-base-patch32`, `laion/CLIP-ViT-B-32-laion2B-s34B-b79K`)은 받지 않았다. 라이선스 표시(앞은 메타데이터 없음, 뒤는 MIT)와 달리 두 모델 카드 모두 "Any deployed use case of the model - whether commercial or not - is currently out of scope"라고 적어 상업 서비스 검사에 쓸 수 있는지 불분명하다(2026-12-15 확인). 로드맵의 CLIP-I 보조 기록은 같은 계열(이미지·글 대조 학습)인 SigLIP으로 대신한다.
- 배경 제거는 BiRefNet 공식 ONNX만 쓴다. Hugging Face판(`ZhengPeng7/BiRefNet`, 허브 API `license:mit`)은 `timm`·`kornia`·`einops`(지금 venv에 없음)를 부르는 원격 코드라 쓰지 않는다. RMBG(`briaai/RMBG-1.4`·`2.0`)는 자체 라이선스(`license:other`)이고 1.4 카드가 "source-available model for non-commercial use"라고 적어 쓰지 않는다(2026-12-15 확인).
- 번호판 후보 중 쓰지 않은 것(`docs/design/worker-plate-blur.md` 2장): `ankandrew/open-image-models`의 YOLOv9 번호판 가중치는 코드는 MIT지만 GPL-3.0인 `WongKinYiu/yolov9` 포크로 학습했고 저자가 가중치 라이선스를 확답하지 않았다(이슈 #20·#22). Ultralytics(YOLOv5·v8·v11)로 학습한 가중치는 MIT 표시가 있어도 AGPL-3.0 파생일 수 있어 쓰지 않는다.
- 모델 파일을 R2 `models/`에 버전별로 올려 두는 일은 GPU 장비 설치 때 한다(planA 10장).

## 2. 폰트

| 파일 | 출처 | 라이선스 |
| --- | --- | --- |
| `worker/assets/fonts/Pretendard-ExtraBold.otf` | github.com/orioncactus/pretendard | SIL Open Font License 1.1 (원문 `worker/assets/fonts/LICENSE.txt`). 폰트만 따로 팔 수 없고 이름 Pretendard는 예약됨 |

## 3. 음악

모두 Free Music Archive의 CC0 1.0 곡이다. 곡 페이지의 라이선스 문구를 2026-12-10에 직접 확인했다.

| 곡 | 작가 | 쓰는 곳 | 목록·해시 |
| --- | --- | --- | --- |
| Doodles | HoliznaCC0 | 홍보 영상(서비스) | `worker/assets/music/LICENSES.txt` |
| Projector Screen | HoliznaCC0 | 홍보 영상(서비스) | 위와 같음 |
| Pop City | Komiku | 홍보 영상(서비스) | 위와 같음 |

우리 계정 릴스(개발 일지, 전후 비교, 가상 상품, 커머스 변형)는 2026-12-17부터 배경음악을 넣지 않는다(사용자 결정). 그때까지 개발 일지가 쓰던 `devlog/music/`(위 셋과 Bubbles)은 지웠다.

## 3.1 효과음

모두 OpenGameArt.org의 CC0 1.0 소리다. 페이지의 License(s) 칸이 CC0 하나뿐인 것을 2026-12-17에 직접 확인했다. 우리 계정 릴스에만 쓴다.

| 소리 | 올린 사람 | 쓰는 곳 | 목록·해시 |
| --- | --- | --- | --- |
| Air whoosh | pyranostudios | 장면 전환 | `worker/assets/sfx/LICENSES.txt`(받기 `worker/scripts/fetch_sfx.sh`) |
| pop! | 0f9ran | 첫 화면 | 위와 같음 |
| Pleasing Bell Sound Effect | Spring Spring | 끝 화면 | 위와 같음 |

## 4. 스티커

Fluent Emoji(Microsoft) 3D PNG 8개를 커밋 `1ffb34c752ecf5d402f04cfb4b392c77f57c54bc`로 고정해 받는다. 저장소 `LICENSE`(MIT)를 2026-12-11에 직접 읽었다. 영상 안 출처 표기 의무는 없고 저작권·허락 고지를 보관한다.

| 태그 | 그림 | 라이선스 | 목록·해시 |
| --- | --- | --- | --- |
| `laugh`, `clap`, `heart`, `fire`, `surprise`, `idea`, `thumbs_up`, `question` | Face with tears of joy, Clapping hands, Red heart, Fire, Astonished face, Light bulb, Thumbs up, Red question mark | MIT (원문 `worker/assets/stickers/LICENSES.txt`) | `worker/scripts/fetch_stickers.sh` |

## 5. 개발 일지 원본 영상

YouTube에서 "Creative Commons Attribution license (reuse allowed)"로 올라온 영상만 쓰고, 캡션과 끝 카드에 출처를 붙인다. 사람이 나오는 영상은 쓰지 않는다(원본 얼굴 검사와 4초 간격 눈 확인, 손도 사람으로 본다). 목록과 출처 문구의 원본은 `devlog/sources.py`의 `SOURCE_CREDITS`다.

## 5-1. 소개 화면 결과물 원본 영상 (결정 2026-12-16, 사용자)

범위는 소개 화면(`/`)의 결과물 갤러리에 올리는 숏폼만이다. 개발 일지(devlog)는 5절 규칙(사람 나오는 영상 금지)을 그대로 지키고 `devlog/sources.py`도 바꾸지 않는다.

- 출처: YouTube(`yt-dlp`)는 쓰지 않는다. 공식 다운로드를 주는 무료 영상 사이트에서 공식 API나 사이트가 주는 다운로드로만 받는다(스크래핑 없음). 사이트마다 라이선스 원문(상업적 사용, 크레딧, 사람 등장 영상 제한, 서비스 홍보 쓰임 제한)을 직접 읽고 아래 표에 적는다.
- 장르: 브이로그·여행·스포츠, 요리·음식을 중심으로 한다. 말하는 사람(인터뷰·팟캐스트형)은 숏폼으로 매력 있어 보이는 것만 쓴다. 강연처럼 숏폼으로 관심을 끌기 어려운 영상과 게임 플레이는 뺀다.
- 사람 등장: 사이트 라이선스가 허용하는 범위 안에서 영상에 나오는 사람을 허용한다. 5절의 "사람이 나오는 영상은 쓰지 않는다"를 소개 화면에 한해 이렇게 바꾼다.
  - 모르는 행인이 크게 나오는 장면은 결과물에서 뺀다.
  - 편마다 원본 제목·작가·주소·라이선스 크레딧을 단다. 원작자가 우리 서비스를 추천하는 것처럼 보이게 쓰지 않는다.
  - 요청이 오면 바로 내린다.
- 유료 광고·협찬 표시가 있는 영상, 실존 유명인, 방송사 클립은 쓰지 않는다. 사칭이나 얼굴 바꾸기는 하지 않는다.
- 원작자가 아닌 사람(가족 포함)의 얼굴이 크게 나오는 편은 쓰지 않는다(2026-12-16, 사용자). 서핑 원본의 "엄마가 서핑을 싫어했던 이유" 편을 이 까닭으로 뺐다.
- 고른 영상과 확인 근거는 `docs/review-verification/landing-showcase.md`에 적는다.

| 사이트 | 받는 길 | 라이선스 원문에서 확인한 것(2026-12-16) | 이번 쓰임 |
| --- | --- | --- | --- |
| Wikimedia Commons | 공식 MediaWiki API(키 없음), `upload.wikimedia.org` 원본·변환본 | 파일마다 라이선스가 다르다. CC BY 3.0 법률 문구: 상업적 쓰임 제한 없음, 2차 저작물 허용(바꿨다는 표시), 작가·제목·주소 표시, 원작자의 후원·추천을 암시하지 않기(4(b)), 원작자 명예를 해치는 변형 금지(4(c)). Commons 지침 "Photographs of identifiable people": 저작권 라이선스와 별개로 찍힌 사람의 권리가 있고 "Commercial use … usually requires consent" | CC BY·CC0만. Commons 파일 설명의 라이선스 틀에 더해, YouTube에서 옮긴 파일은 원본을 YouTube Data API `videos.list` `status.license`(`creativeCommon`)로 다시 확인한다(Commons 검토 틀 `LicenseReview`가 아직 비어 있는 파일이 많다). 사람은 영상을 올린 작가 본인이나 일하는 모습(요리사·노점) 위주로 고르고, 얼굴이 크게 오래 나오는 장면은 피한다 |
| Pexels | 공식 API(키 필요) | "Attribution is not required", 수정 허용, 광고·마케팅 예시 있음. 금지: "Identifiable people may not appear in a bad light or in a way that is offensive", "Don't imply endorsement of your product by people or brands on the imagery" | 키가 없어 이번에는 안 씀 |
| Pixabay | 공식 API(키 필요) | 크레딧 불필요, 수정 허용. 금지: 그대로 재배포, 상표가 보이는 내용의 상업적 쓰임, 알아볼 수 있는 사람이 나오는 내용을 부도덕·불법하게 쓰기, 오해를 부르는 쓰임. "only the full Content License is legally binding" | 키가 없어 이번에는 안 씀 |

## 6. 주요 파이썬 패키지

| 패키지 | 라이선스 | 고정 위치 |
| --- | --- | --- |
| opencv-python-headless | Apache 2.0 | `worker/requirements.txt` |
| mlx, mlx-whisper | MIT | `worker/requirements-mac.txt` |
| onnxruntime, onnxruntime-gpu | MIT | `worker/requirements-cpu.txt`·`requirements-mac.txt`(onnxruntime), `worker/requirements-gpu.txt`(onnxruntime-gpu) |
| faster-whisper, ctranslate2 | MIT | `worker/requirements-cpu.txt` |
| av(PyAV) | BSD-3-Clause(휠 안 FFmpeg 라이브러리는 FFmpeg 라이선스) | `worker/requirements-cpu.txt` |
| nvidia-cublas-cu12, nvidia-cudnn-cu12 | NVIDIA 라이선스. 재배포하지 않는다 | `worker/requirements-gpu.txt` |
| Pillow | MIT-CMU(HPND) | `worker/requirements.txt` |
| FFmpeg(시스템 설치) | LGPL/GPL(빌드 옵션에 따름). 실행 파일을 따로 불러 쓰고 함께 배포하지 않는다 | 해당 없음 |
