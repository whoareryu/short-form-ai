# 서버 이전 사전 준비 검증 (WSL 데스크탑)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

계획은 `docs/plans/server-wsl-migration.md`. 2026-12-12 이 PC(WSL Ubuntu 24.04, RTX 5060 Ti 16GB, 드라이버 621.47)에서 실행한 것만 적는다.

## ffmpeg 8.1.4 (BtbN `ffmpeg-n8.1-latest-linux64-gpl-8.1`, `~/.local/bin/ffmpeg`)
- `checksums.sha256`과 일치. `-encoders`에 `h264_nvenc`.
- 1920x1080 30fps 10초 `testsrc2`를 `h264_nvenc -preset p4 -b:v 8M`으로 인코딩: 0.40초, 결과 h264 1920x1080 10.0초.
- 작업자 `video_encoder()` → `['-c:v', 'h264_nvenc', '-preset', 'p4']`, `hdr_to_sdr_supported()` → True(apt ffmpeg 6.1.1에서는 False).
- `worker/tests/test_render_handler.py::test_render_hdr_source_matches_youtube_sdr`(아이폰 HLG를 NVENC로 렌더해 유튜브 SDR과 평균 오차 12 미만): 통과. apt ffmpeg에서는 건너뛰던 테스트다.
- 작업자 테스트 전체 399 통과, 1 건너뜀(`CUTPICK_LLM_LIVE`). devlog 테스트 150 통과.

## 운영 작업자 venv (`~/srv/short-form/worker/.venv`, `requirements-gpu.txt --excludes excludes-gpu.txt`)
- `ctranslate2.get_cuda_device_count()` 1, onnxruntime 제공자 TensorRT·CUDA·CPU.
- `LD_LIBRARY_PATH` 없이 large-v3-turbo float16 받아쓰기: `libcublas.so.12`를 못 찾아 실패.
- venv 안 `nvidia/cublas/lib`, `nvidia/cudnn/lib`를 `LD_LIBRARY_PATH`에 넣으면 3초 무음 받아쓰기가 돈다(11.7초, 첫 실행). 그래서 서비스 파일에 넣었다.

## 단위 파일
- `systemd-analyze verify`(worker 서비스, devlog 서비스·타이머 3쌍, 백업 서비스·타이머): 오류 없음.
- `systemd-analyze calendar`: `*-*-* 12:00:00 Asia/Seoul`, `19:00`, `23:55`, `04:30` 모두 다음 실행 시각이 한국 시간으로 나온다.
- 백업 R2 업로드(`backend/scripts/backup_db.sh`)는 운영 컨테이너가 없어 아직 실행하지 않았다(`bash -n`만).

## docker-ce (2026-12-14)
- Docker Desktop 연동을 끄고 docker-ce 29.10.2, Compose v5.8.1 설치. `systemctl is-enabled docker` enabled. CutPick 단위 5개(작업자 서비스, 타이머 4개)는 `/etc/systemd/system`에 있고 모두 disabled.
- 개발용 `backend/docker-compose.yml` Postgres가 새 엔진에서 healthy.
- `scripts/check.sh` 종료 코드 0: 백엔드 585 통과, 작업자 399 통과·1 건너뜀, devlog 150 통과, 화면 타입 검사 통과.
