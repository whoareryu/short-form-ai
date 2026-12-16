# 분석 결과 캐시 검증

허브: [루트 CLAUDE.md](../../CLAUDE.md)

설계는 `docs/design/worker-analysis-cache.md`. 2026-12-17, 같은 GPU PC(RTX 5060 Ti, WSL), 개발 venv, 운영 단위 파일과 같은 `LD_LIBRARY_PATH`(cublas, cudnn, cu13). 실행한 것만 적는다.

## 원본 해시 비용
- `RUdr1uxnZwk.mp4`(187MB) 전체 sha256(1MiB씩 읽기): 0.118, 0.101, 0.102초. 같은 영상의 전처리+분석(약 111초, `docs/review-verification/worker-gpu-pc.md`)의 0.1% 안팎이다.

## 두 번 처리 (실제 모델)
측정 스크립트는 저장소 밖(임시). `handle_preprocess`와 `handle_analyze`를 file:// 원본·산출물로 차례로 두 번 불렀다. 캐시 폴더는 빈 임시 폴더, GPU 잠금(`gpu_lock`) 안에서 돌렸다. 첫 번째 전처리에는 모델 올리기가 들어 있다.

| 영상 | 회 | 전처리 | 분석 | 합계 |
| --- | --- | --- | --- | --- |
| `6eSgPriznPQ`(395초, 인물 6명, 문장 100개) | 1(미적중) | 32.21초 | 17.94초 | 50.15초 |
| | 2(적중) | 0.68초 | 0.10초 | 0.78초 |

- 두 번째의 결과(complete 본문)는 첫 번째와 같았고, `analysis/faces.json`·`analysis/stt.json`·`persons/p1~p6.jpg`는 바이트까지 같았다(`cmp`).
- 캐시 항목 두 개의 크기는 합쳐 264KB였다.
- 남은 0.78초는 원본 복사·sha256, probe·무음 판정(전처리), 모델 올리기 확인, 산출물 쓰기다.

## 테스트
`worker/tests/test_analysis_cache.py`(처음 19개, 가짜 모델·합성 영상):
- 캐시: 적중·미적중, 키가 단계·원본·버전마다 다름, 만료(적중해도 연장 안 됨, 넣을 때 만료 항목 정리), 용량 상한(오래된 것부터), 깨진 항목 네 가지(잘린 파일, 깨진 manifest, 없는 파일, 다른 키) → 지우고 미적중, 쓰기 실패는 예외 없음, 기본 설정(200MB·7일, 14일 상한, 0이면 끔), 이름이 달라도 내용이 같으면 적중, 코드 해시가 파일 내용을 따름.
- analyze: 두 번째에 받아쓰기를 부르지 않고 결과·stt.json이 같음, 모델(`cache_id`)이나 코드가 바뀌면 다시 계산, 깨진 항목이면 다시 계산해 같은 결과, `cache_id`가 없으면 캐시를 쓰지 않음.
- preprocess: 두 번째에 검출기를 부르지 않고 결과·faces.json·썸네일이 바이트까지 같음, 모델 파일이 바뀌면 다시 찾음.
- 작업자 전체 534 통과·9 건너뜀, devlog 245, studio 176, harness 207 통과, 프론트 타입 검사 통과, 문서 그래프 통과(2026-12-17).

## QA 뒤 고침 (2026-12-17)
- 동시 지우기 경쟁: QA 재현 스크립트(저장소 밖, 8개 프로세스가 같은 키 6개를 400번씩 get·put, 상한 2000바이트)로 고치기 전 코드는 `IsADirectoryError` 136번이 호출자까지 올라왔다. 고친 뒤(`_remove`가 `OSError`를 삼키고, `put` 안의 정리와 `cached`의 캐시 쪽 단계를 감쌈) 0번, 틀린 내용 0번이었다.
- 같은 경쟁을 보는 테스트 `test_concurrent_processes_never_raise_or_read_wrong_data`(8개 프로세스 × 150번)는 예전 `_remove`로 바꿔 돌리면 실패하는 것을 확인했다.
- 더한 것: 얼굴 찾기 키에 `media/probe.py`·`render/compose.py`, 두 단계 키에 ffmpeg·numpy·Pillow 판, 캐시 폴더 `0700`, 숫자가 아닌 설정은 경고 뒤 기본값.
- 더한 테스트: 오래된 임시 폴더만 지움, 정리 실패가 put 호출자에게 번지지 않음, 버전·읽기·쓰기 실패가 계산으로 넘어감, 계산 실패는 한 번만 돌고 올라감, 도구 판이 바뀌면 미적중, 폴더 권한, 잘못된 설정, preprocess 코드·검출 경로가 바뀌면 다시 찾음. `worker/tests/test_analysis_cache.py` 33개 통과.

## 하지 않은 것
- 운영 작업자에서의 적중률(배포 뒤 로그 `분석 캐시 적중`으로 본다).
- mlx(맥) 받아쓰기 경로의 실측.
