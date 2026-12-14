# GPU PC 실기 측정 (RTX 5060 Ti, WSL)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

`docs/design/worker-linux-gpu.md` 7.2의 3~4번(planA 9장 8번 "10분 영상 성능"). 2026-12-14, WSL Ubuntu 24.04, RTX 5060 Ti 16GB(드라이버 621.47), ffmpeg 8.1.4(BtbN), 개발 폴더 `worker/.venv`(`requirements-gpu.txt`). 실행한 것만 적는다.

## 방법
- `python -m runner.local samples/<영상>.mp4 --out out/gpu-<영상>`을 `/usr/bin/time -v`로 감쌌다. `LD_LIBRARY_PATH`는 venv 안 cuBLAS·cuDNN, LLM은 내 Claude 로그인(`CUTPICK_LLM_AUTH` 비움).
- VRAM은 `nvidia-smi --query-gpu=memory.used -lms 500`의 최댓값. 기준선(시작 때 값)에는 운영 작업자(대기 중)와 데스크톱이 쓰는 몫이 들어 있다. 운영 작업자는 켜 둔 채였다(사용자 결정 2026-12-14). 측정 동안 운영 작업은 들어오지 않았다(작업 큐 succeeded 2건 그대로).
- 인코더는 `video_encoder()`가 `h264_nvenc`를 골랐다(같은 날 확인, `docs/review-verification/server-wsl-prep.md`).

## 결과
| 영상(길이) | 숏츠 | 전처리 | 분석(받아쓰기) | plan(LLM) | 렌더 | 전체(wall) | 최대 RSS | 최대 VRAM(기준선) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `myMw9XIPGTc`(604초) | 4 | 67.75 | 19.26 | 27.47 | 128.68 | 4:04 | 2.25GiB | 3811MiB(1261) |
| `RUdr1uxnZwk`(586초) | 5 | 88.81 | 22.30 | 30.12 | 96.31 | 3:58 | 2.21GiB | 5120MiB(1171) |
| `6eSgPriznPQ`(395초) | 3 | 49.67 | 14.19 | 18.67 | 49.13 | 2:12 | 2.21GiB | 3928MiB(1323) |

- planA 11장 "10분 1080p 영상 전체 15분 이내": 세 영상 모두 통과(가장 긴 것 4분 4초).
- 받아쓰기는 맥 mlx(`docs/review-verification/worker-mac-pipeline.md`, 같은 영상 31.90초)보다 빠르다(19.26초).
- 맥 기록(2026-12-10)의 전처리 0.37초는 얼굴 처리가 구현되기 전 값이라(그 기록의 "돌리지 않았다" 항목) 비교하지 않는다. 렌더는 맥 38.72초 → 128.68초로 늘었는데, 그 사이 들어온 기능 차이와 장비 차이 중 무엇 때문인지는 재지 않았다.
- 전처리와 렌더가 전체의 70% 이상을 차지한다. 줄이려면 이 둘의 단계별 시간을 먼저 잰다.

## 하지 않은 것
- 7.1 일치 CER 재측정, 7.2 6번 CPU 줄 확인(`CUDA_VISIBLE_DEVICES=`), 숏츠 품질 눈 검사.
