# 작업자 리프레이밍 구현 검증

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-11 · 설계: `docs/design/worker-reframe.md` · 장비: 맥북(FFmpeg 8, `h264_videotoolbox`)

## 1. 테스트
- `worker/tests/test_reframe.py`: 데드존 안 떨림은 키 1개, 최대 속도(크롭 폭 40%/초) 넘지 않음, 컷 경계에서 같은 `t` 키 두 개, 한 컷 안 트랙 바뀜(0.2초 뒤 새 트랙)에서 순간 이동, 크롭 범위 자르기, 주인공 없음·세로 원본 → 빈 목록, 보임 56%는 끄고 64%는 켬, 멀리 떨어진 다른 얼굴 26%는 끄고 16%는 켬, `near_person_id` 트랙은 주인공으로 셈. 실제 FFmpeg로 밝기 띠(640×360, 왼쪽 0 → 오른쪽 255) 3초 영상을 렌더해 화면 가운데 밝기가 프레임별 크롭 x의 원본 밝기와 3 이내로 맞음(머묾 → 직선 이동 → 순간 이동).
- `worker/tests/test_render_blur.py`: 리프레이밍 + 얼굴 흐림(두 단계 경로)에서 크롭 화소로 옮긴 상자 안이 흐려지고 크롭 안 다른 곳은 그대로.
- `worker/tests/test_plan_handler.py`: `reframe_enabled`·주인공·`faces.json`이 모두 있을 때만 EDL `reframe`이 채워짐.
- 백엔드: plan payload의 `protagonist_person_ids`·`reframe_enabled`, 주인공 요청의 `reframe_enabled`(기본 참, 다른 값으로 다시 보내면 409).
- 마이그레이션 `9a489c04dc09`(`editing_projects.reframe_enabled`, 기본 true)는 `app_test`에서 upgrade → downgrade -1 → upgrade, `alembic check` 차이 없음.

## 2. 실제 영상
`worker/samples/myMw9XIPGTc.mp4`(1920×1080, 29.97fps)와 이미 있는 `worker/out/faces/myMw9XIPGTc/analysis/faces.json`, `worker/out/rules2/myMw9XIPGTc/artifacts/edl/short-{1,2}.json`을 쓰고 주인공은 `p1`로 했다. 크롭은 606×1080(1080×9/16을 짝수로).

| 숏폼 | 길이 | 주인공 보임 | 멀리 떨어진 다른 얼굴 | 판정 | 키 | 얼굴 중심이 크롭 밖 | 최대 이동 속도 | 움직인 시간 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| short-1 | 39.7초 | 10% | 0% | 끔(지금 배치) | 0 | - | - | - |
| short-2 | 38.4초 | 99% | 3% | 켬 | 18 | 0/192 표본 | 출력 285px/초 | 41% |

- short-1은 얼굴이 원본 위 끝에 잘려 트랙이 짧게만 잡혀(트랙 대부분 `person_id` null, `near_person_id` p1, 0.2~2.4초) 보임 비율이 낮다.
- short-2는 손에 든 셀카 영상이라 움직인 시간이 41%다(설계의 "앉아서 말하는 숏폼 10% 이하"와 다른 종류).
- 1초 간격 contact sheet(short-2, 리프레이밍과 지금 배치)를 직접 봤다. 38칸 모두 얼굴이 화면 안에 있고, 이웃 칸 사이 크롭이 튀지 않는다. 원본에 박힌 자막·글자는 좌우가 잘린다.
- 얼굴 상자가 훅 띠(출력 y 160~460)에 걸친 표본은 192/192(100%)다. 근접 셀카라 눈이 늘 훅 띠 뒤에 있다(설계 7장 질문 4).

## 3. 렌더 시간
같은 short-2 EDL(하이라이트 자막), 흐림 없음, 두 번씩 `render_short`:

| 방식 | 1회 | 2회 |
| --- | --- | --- |
| 지금(흐린 배경) | 17.03초 | 17.66초 |
| 리프레이밍(sendcmd 크롭) | 17.67초 | 17.64초 |

차이가 측정 흔들림 안이다.

## 훅 띠 결정 뒤(2026-12-11)
- 위 결과로 설계 7장 질문 4를 다시 정했다: 리프레이밍한 숏폼은 훅 띠를 처음 3초만 보인다.
- `worker/tests/test_render_handler.py`의 `test_reframed_hook_shows_only_first_seconds`가 6초 숏폼에서 훅이 0~3초, 4초 숏폼(안내 화면 2초부터)에서 0~2초인 것을 확인한다(고치기 전 실패, 고친 뒤 통과).
