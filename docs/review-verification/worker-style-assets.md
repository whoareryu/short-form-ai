# 자막 템플릿 2종(풀자막·하이라이트) 검증 기록

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-11 · 대상: EDL 자막 `word_times`, plan 처리기, render 처리기의 `style` 처리 · 설계: `docs/design/worker-style-assets.md`(MVP 범위만, 스티커·LUT 제외)
> 실제로 실행한 것과 그 결과만 적었다.

## 1. 자동 테스트
- `backend/tests/pure/editing/test_edl.py`: `word_times`가 없거나 `null`이면 받고, 낱말 수가 다름·자막 구간 밖·역순·`start > end`·쌍이 아님·문자열·251개를 거절한다. `test_contracts.py`가 스키마와 DTO 키가 같은지 확인한다.
- `worker/tests/test_subtitles.py`: 조각마다 `word_times`가 낱말 수와 같고 시간순이며 조각 안에 있다. 고친 문장은 글자 수 비율이다.
- `worker/tests/test_plan_handler.py`: EDL 자막의 `word_times`가 출력 기준 초로 옮겨지고 모든 자막에서 위 규칙을 지킨다.
- `worker/tests/test_overlays.py`: 하이라이트 PNG는 낱말마다 한 장, 1080×1920 RGBA, `SUB_TOP` 위는 투명. k번째 장의 노란 바탕이 k번째 낱말 자리에 있다. 장 사이 빈틈이 없다. 이모지만 있는 낱말은 장을 만들지 않는다.
- `worker/tests/test_render_handler.py`: `build_command`를 가로채 덧씌우기 목록을 본다. `highlight`는 낱말별 구간이 나오고 안내 화면 전에서 끊긴다. `full_subtitle`, `style` 없는 옛 payload, `word_times` 없는 옛 EDL은 조각마다 한 장이다. 실제 FFmpeg로 두 스타일을 3초씩 렌더하고, 하이라이트는 0.7초 프레임에서 노란 바탕이 왼쪽(첫 낱말), 2.2초 프레임에서 오른쪽(둘째 낱말)에 있음을 픽셀로 확인했다.
- `./scripts/check.sh` 통과(백엔드 584, 작업자 352 통과·1 건너뜀, devlog 154, 프론트 타입 검사).

## 2. 실제 영상으로 눈 확인
- 영상: `worker/samples/6eSgPriznPQ.mp4`(CS 강사 인터뷰). `worker/out/6eSgPriznPQ/artifacts/analysis/stt.json`의 문장으로 plan 처리기(`handle_plan`)를 가짜 LLM 응답으로 돌려 281.4초부터 56.1초짜리 숏폼 하나를 만들었다(자막 조각 20개, 낱말 99개, `word_times`가 빈 조각 0개).
- 같은 EDL을 `render_short`로 `full_subtitle`, `highlight` 두 번 렌더하고 1초 간격 contact sheet를 만들어 보았다(`ffmpeg -vf "fps=1,scale=270:-1,tile=8x7"`, 파일은 git에 넣지 않는 임시 폴더).
- 풀자막: 지금과 같은 모양(흰 글씨, 강조 단어 "실패를" 노란 글씨).
- 하이라이트: 프레임마다 노란 둥근 바탕의 검은 낱말이 문장 안에서 앞에서 뒤로 옮겨 간다. 훅 제목·안내 화면·안내 화면 전 자막 내림은 풀자막과 같다.
- 낱말 칠하기가 소리와 맞는지는 영상을 소리와 함께 보지 않아 확인하지 못했다.

## 3. 렌더 시간(56.1초 숏폼, Apple M5, FFmpeg 8.1.2)
| 회차 | 풀자막(PNG 22장) | 하이라이트(PNG 97장) |
| --- | --- | --- |
| 1차 0 | 13.3초 | 15.2초 |
| 1차 1 | 13.9초 | 15.9초 |
| 1차 2 | 21.5초 | 31.0초 |
| 2차 0 | 34.3초 | 41.8초 |
| 2차 1 | 37.4초 | 33.5초 |
| 2차 2 | 22.9초 | 25.4초 |

같은 맥에서 다른 작업(받아쓰기 측정)이 CPU를 함께 쓰던 때라 회차마다 흔들렸다. 조용했던 1차 0·1회차 기준 하이라이트가 약 1.14배 느리다. 설계의 기준(2배)보다 작아 PNG 자르기는 하지 않았다. 바탕 그림(테두리·흐린 그림자)은 조각마다 한 번만 그리고 낱말마다 노란 바탕만 더한다.

## LUT 프리셋 3개(2026-12-11)
- `worker/render/luts.py`가 `warm`·`cool`·`vivid` 17×17×17 .cube를 렌더 때 작업 폴더에 쓰고, `render/compose.py`가 9:16 화면 직후·덧씌우기 전에 `lut3d`를 넣는다. plan은 `fun`이면 `filter: "warm"`, `serious`면 `null`.
- `worker/tests/test_luts.py`: 회색(0x808080) 화면을 실제 FFmpeg `lut3d`에 넣어 `warm`은 빨강이 오르고 파랑이 내리며 초록은 2 이내, `cool`은 반대, `vivid`는 색 화면(0xb06040)의 채널 폭이 1.08배 넘게 벌어지고 회색은 회색으로 남는 것을 확인했다. 모르는 id는 `ValueError`.
- `worker/tests/test_render_handler.py`의 `test_filter_writes_lut_and_passes_it`: `filter`가 있으면 `filter.cube`가 `build_command`로 넘어가고 실제 렌더가 끝나며, `sepia`는 실패한다. `test_plan_handler.py`가 분위기별 `filter`를 본다.
- 눈 확인: `worker/samples/ba-flowers-macro.mp4` 30~34초를 네 가지(없음·warm·cool·vivid)로 렌더해 2초 프레임을 나란히 봤다. warm은 노랗게, cool은 청록으로, vivid는 꽃 색이 조금 진해졌고 훅·자막 흰 글자는 네 장 모두 같았다.
- 속도(같은 원본 30초 숏폼, 맥북 M5, `THREADS`=4, videotoolbox, 두 번씩): LUT 없음 4.1·4.0초, `warm` 9.0·9.2초, `vivid` 8.9·9.0초로 약 2.2배다.
  - `interp=trilinear`(9.0초)와 `lut3d` 뒤 `format=yuv420p`(9.5초)는 줄이지 못해 기본값으로 뒀다.
  - FFmpeg 단독(스레드 제한 없음)으로 같은 30초에 `scale`만 3.5초, `lut3d`를 더하면 5.8초였다. 4스레드 제한에서 화소당 계산이 그대로 드러난 것으로 본다(원인을 따로 재지는 않았다).

## 스티커 8개(2026-12-11)
- 출처 확인: `gh api repos/microsoft/fluentui-emoji/license`가 `MIT`, 커밋 `1ffb34c752ecf5d402f04cfb4b392c77f57c54bc`의 `LICENSE` 원문(raw.githubusercontent.com)을 읽어 MIT 전문을 확인했다. README에는 라이선스 문단이 따로 없다. 같은 커밋의 파일 목록에서 태그마다 3D PNG 경로를 찾았다.
- 받기: `worker/scripts/fetch_stickers.sh`로 8개를 받았다. `file`로 모두 `PNG image data, 256 x 256, 8-bit/color RGBA`를 확인한 뒤 한 줄로 이어 붙여 직접 봤다. laugh=웃다 우는 얼굴, clap=박수, heart=빨간 하트, fire=불꽃, surprise=놀란 얼굴, idea=전구, thumbs_up=엄지, question=빨간 물음표로 태그와 맞았다. 그림은 git이 무시하고 `worker/assets/stickers/LICENSES.txt`(출처, 해시, MIT 원문)만 넣는다.
- 자동 테스트(가짜 LLM 실행기, 가짜 그림을 tmp에 만들어 `STICKER_DIR`을 바꿔 끼움):
  - `worker/tests/test_llm.py`: `pick_stickers`가 맞는 응답을 받고, 없는 번호·없는 태그·같은 조각 중복을 버리고 3개로 자른다. 형식 오류는 한 번 다시 묻고 빈 목록, CLI 실패도 빈 목록, 조각이 없으면 부르지 않는다. 자막은 `<transcript_json>` 블록 안에만 있고 닫는 태그를 흉내 내지 못한다.
  - `worker/tests/test_plan_handler.py`: `fun` 숏폼은 고른 조각의 시각과 고정 자리로 EDL `stickers`가 들어가고, `serious`는 스티커를 묻지 않으며(LLM 호출 3번), 스티커 LLM이 실패해도 plan은 스티커 없이 끝난다.
  - `worker/tests/test_overlays.py`: `sticker_png`가 1080×1920 RGBA이고 그림 자리(128px 정사각형)만 불투명, 바깥은 투명. 모르는 태그는 `ValueError`, 그림 없음은 `FileNotFoundError`.
  - `worker/tests/test_render_handler.py`: 덧씌우기 목록에서 스티커가 안내 화면 전에 끊기고 그 뒤에 시작하는 것은 빠지며, 같은 태그·자리는 PNG 한 장을 다시 쓴다. 모르는 태그·그림 없음은 render 실패. 실제 FFmpeg 렌더에서 스티커 구간에만 그 자리가 빨갛다.
- 눈 확인: `worker/out/RUdr1uxnZwk/artifacts/edl/short-4.json`(면접 삼행시, 16.7초, 자막 조각 11개)의 자막으로 `pick_stickers`를 실제 `claude -p`(내 로그인)로 한 번 불렀다. 결과는 6번 "아 김세기 하지 마십시오", 8번 "민원 들어오고 있잖아요", 10번 "우짤라고?"에 모두 `laugh`. 이 EDL에 `filter: warm`을 넣어 `render_short(style="highlight")`로 렌더했다(15.4초, 옛 EDL이라 `word_times`가 없어 자막은 풀자막 모양).
  - 처음 자리 `x=0.8, y=0.32, scale=1.0`(256px): 스티커 아래쪽 약 86px가 가로 원본 앞 화면 윗변(y 656)에 걸쳐 면접관 머리 바로 위에 닿았다. 얼굴은 가리지 않았지만 붙어 보였다.
  - 바꾼 자리 `x=0.8, y=0.29, scale=0.7`(179px, y 467~646): 훅 띠와 앞 화면 사이의 흐린 배경 안에만 놓여 얼굴·훅 제목·자막을 가리지 않았다. 1초 간격 contact sheet(`fps=1,scale=270:-1,tile=6x3`)에서 9~12초와 14초 프레임에 스티커가 보이고 안내 화면(14.7초~)에는 없다. 파일은 git에 넣지 않는 임시 폴더에 두었다.
  - 같은 태그가 0.6~0.9초 틈을 두고 세 번 나와 깜빡이듯 다시 뜬다.
- 리프레이밍 화면(얼굴이 화면을 채움)과 세로 원본에서 이 자리가 얼굴을 가리는지는 렌더해 보지 않았다.

## 스티커 깜빡임과 꽉 찬 화면 자리(2026-12-11)
- 같은 태그가 2초(`STICKER_MERGE_GAP`) 안에 다시 뜨면 앞 스티커를 늘려 하나로 잇는다(`merge_stickers`). `worker/tests/test_plan_handler.py`의 `test_same_tag_stickers_close_together_merge`가 1.0~2.5·3.5~4.0·5.0~6.0초 `laugh`가 1.0~6.0초 하나로, 다른 태그 뒤나 4초 떨어진 것은 따로 남는 것을 본다(고치기 전 실패).
- 리프레이밍 숏폼과 세로 원본은 영상이 화면을 채워 얼굴이 훅 띠 아래까지 오므로 스티커를 자막 바로 위(`STICKER_Y_FULL` 0.62, 2026-12-27 릴스 자막 배치 가이드로 0.453)로 옮긴다(`place_stickers`). `test_stickers_move_down_when_video_fills_screen`이 가로 0.29, 리프레이밍·세로 0.453을 본다.
- 눈 확인: `myMw9XIPGTc` short-2 리프레이밍 EDL에 `surprise`·`laugh`·`heart`를 넣어 렌더하고 세 스티커가 뜬 순간의 프레임을 봤다. 셋 다 턱 아래 어깨 높이 오른쪽에 놓여 눈·입을 가리지 않았고, 자막 윗줄과도 겹치지 않았다. 세로 원본은 같은 꽉 찬 배치라 따로 렌더하지 않았다.
