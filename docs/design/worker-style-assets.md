# 스타일 자산: 자막 템플릿 2종, 스티커, LUT

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨(2026-12-11, 8장·7장의 질문은 모두 문서의 추천 답으로)

## 1. 왜, 지금 어디까지 있나
기획서(`docs/plans/planA.md` 4·8·9장)는 분위기(진지/재미)에 따라 자막 템플릿 2종(풀자막, 하이라이트)을 입히고, 준MVP로 스티커와 LUT 필터를 더한다고 적었다. 9장 6단계의 검증 기준은 "두 템플릿 모두 렌더됨"이다.

코드로 확인한 지금 상태:

| 항목 | 지금 | 근거 |
| --- | --- | --- |
| 분위기 판정 | 있음. `judge_mood`가 `serious`/`fun`을 돌려준다 | `worker/llm/tasks.py` |
| 템플릿 id | 이미 있음. EDL 밖의 숏폼 필드 `style`(`full_subtitle`/`highlight`). `STYLE_BY_MOOD`로 정한다. 무음 숏폼은 늘 `highlight` | `worker/runner/handlers/plan.py` |
| 템플릿 id 저장·전달 | 백엔드 `Short.style`(`SubtitleStyle`)에 저장, render payload `shorts[].style`로 작업자에 간다 | `backend/apps/editing/domain/value_objects/short.py`, `docs/spec/editing-worker-contract.md` |
| 화면 | 결과 카드가 "풀자막"/"하이라이트" 이름표만 보인다 | `frontend/components/result/ShortCard.tsx` |
| 렌더 | `style`을 읽지 않는다. `render_short(src, info, edl, work, blur)`는 EDL만 받고 모든 자막을 `subtitle_png` 한 종류로 그린다 | `worker/runner/handlers/render.py`, `worker/render/overlays.py` |
| 단어 시각 | `analysis/stt.json`에 단어 시각이 있고(`Word(start, end, text)`), plan의 `chunk_sentence`가 조각을 나눌 때 쓴다. 그러나 `Cue`와 EDL 자막에는 조각의 `start`·`end`만 남고 단어 시각은 버려진다. 고친 문장(`words=None`)은 `_by_chars`로 글자 수 비율 시각을 만든다 | `worker/stt/whisper.py`, `worker/plan/subtitles.py` |
| EDL `emphasis`(불리언) | 계약에 "하이라이트 효과 자막"으로 있으나 plan이 채우지 않는다(늘 기본값 false) | `backend/apps/editing/app/dtos/edl.py` |
| `stickers`·`filter` | EDL·DTO·계약에 있으나 plan이 만들지 않고 render가 무시한다 | 위와 같음 |
| FFmpeg(이 맥) | `lut3d`·`haldclut` 필터는 있고, libass(`ass`·`subtitles` 필터)는 없다(`ffmpeg -filters`로 확인) | 2026-12-11 확인 |

즉 템플릿을 "고르는" 길은 끝까지 이어져 있고, 빠진 것은 render가 `style`에 따라 다르게 그리는 부분이다.

## 2. 자막 템플릿 2종

### 2.1 무엇이 다른가
| | 풀자막(`full_subtitle`) | 하이라이트(`highlight`) |
| --- | --- | --- |
| 쓰는 때 | 진지(`serious`) | 재미(`fun`) |
| 모양 | 지금 `subtitle_png` 그대로. 흰 글씨, 검은 테두리, 흐린 그림자, 두 줄 이하, 강조 단어 노란 글씨 | 말하는 낱말을 따라 칠하는 카라오케식. 지금 말하는 낱말은 노란 둥근 바탕 위 검은 글씨, 나머지는 풀자막과 같은 흰 글씨. 글자는 조금 크게(80 → 92px 시작) |
| 강조 단어 | 노란 글씨 | 노란 글씨 유지(말하는 낱말 표시와 겹치면 바탕 표시가 이긴다) |
| 시각 단위 | 조각(`start`~`end`) | 조각 안 낱말마다 |

기획서 원문 "하이라이트 구간에만 효과 자막"(자막 일부만 띄움)과는 다르다. 말 영상에서 자막을 빼면 소리 없이 보는 사람이 내용을 놓치므로 모든 자막을 띄우고 효과만 다르게 하기를 추천한다(7장 질문 1).

### 2.2 두 안: ASS(libass)로 바꾸기 / Pillow 넓히기
| 기준 | A. ASS로 바꾸기 | B. 지금 Pillow 방식 넓히기 (추천) |
| --- | --- | --- |
| 설치 | 이 맥의 FFmpeg에 libass가 없다. FFmpeg를 다시 설치해야 하고 GPU PC도 따로 확인해야 한다 | 추가 설치 없음 |
| 한글 폰트 | `fontsdir`로 Pretendard 지정 가능. 다만 글꼴에 없는 글자(이모지) 빼기(`_clean`, `_has_glyph`)를 다시 만들어야 한다 | 지금 처리를 그대로 쓴다 |
| 단어 단위 시각 | `\k` 태그로 카라오케가 기본 기능이다 | 낱말마다 PNG를 한 장씩 만들어 `enable='between(t,…)'`으로 바꿔 끼운다 |
| 모양 맞추기 | 테두리·`\blur`는 되지만 지금 그림자(아래로 밀고 흐린 반투명)와 똑같이 맞추기 어렵다. 풀자막까지 옮기면 지금 모양이 바뀐다 | 두 템플릿이 같은 `_fit`·`_wrap`·`_draw_block`을 써서 줄바꿈·크기가 같다 |
| 렌더 속도 | 필터 하나라 빠르다 | 덧씌우기 입력이 늘어난다(60초 숏폼: 조각 약 30장 → 낱말 약 150장). `_finish`의 overlay 사슬이 길어진다. 느려지면 PNG를 글자 둘레로 잘라 위치만 주는 방법이 있다. 먼저 잰다 |
| 테스트 | 결과를 보려면 영상을 만들어 프레임을 뽑아야 한다 | 지금처럼 PNG 픽셀로 바로 검사한다(`worker/tests/test_overlays.py`) |

추천: B. 설치가 없고, 풀자막 모양이 바뀌지 않고, 테스트가 지금 방식 그대로다. 속도는 6장 검증에서 재고, 풀자막 대비 2배 넘게 느리면 PNG 자르기를 그때 한다.

### 2.3 단어 시각을 render까지 보내기
하이라이트에는 조각 안 낱말 시각이 필요하다. 두 방법:

- 가. (추천) EDL 자막에 선택 필드 `word_times`를 더한다. `[[start, end], …]`, 출력 영상 기준 초, 길이는 `text.split()` 낱말 수와 같다. plan의 `chunk_sentence`는 이미 토큰마다 `(글자, 시작, 끝)`을 갖고 있으므로 `Cue`에 내보내기만 하면 된다. 고친 문장은 지금처럼 `_by_chars` 비율 시각이 들어간다.
- 나. 계약은 그대로 두고 render가 조각 시간을 글자 수 비율로 나눈다. 계약 변경이 없지만 실제 말과 어긋나 보일 수 있다.

가의 변경 범위: `docs/spec/editing-worker-contract.md`(EDL 표 한 줄), `docs/spec/edl.schema.json`, `backend/apps/editing/app/dtos/edl.py`의 `SubtitleCue`(검증: 낱말 수 일치, 시간순, 조각 `start`~`end` 안, 개수 상한), `worker/plan/subtitles.py`의 `Cue`, `worker/runner/handlers/plan.py`(출력 기준 초로 옮길 때 함께 빼기). 화면(`frontend/contracts/`)은 EDL을 받지 않으므로 바뀌지 않는다. 옛 EDL(`word_times` 없음)은 render가 나 방식으로 그린다.

### 2.4 render 쪽 변경
- `render_short`가 숏폼의 `style`을 받는다(`handle_render`가 `short["style"]`을 넘긴다). 없거나 `full_subtitle`이면 지금 그대로.
- `worker/render/overlays.py`에 `highlight_pngs(text, emphasis_words, word_times, work) -> list[(png, start, end)]`를 더한다. 낱말마다 한 장, 첫 낱말 전·낱말 사이 빈틈은 앞 장을 늘려 메운다(글자가 깜빡이지 않게).
- 훅 제목·안내 화면, 안내 화면 전에 자막을 내리는 규칙(`card_start`)은 두 템플릿이 같다.
- 사진 홍보 영상(`promo_render`)은 이번 범위 밖이다.

## 3. 템플릿을 누가 고르나
| 안 | 내용 | 변경 범위 |
| --- | --- | --- |
| 자동만 (MVP 추천) | 지금처럼 `judge_mood` → `STYLE_BY_MOOD` | 없음(이미 있다) |
| 사용자가 고름 | 결과 화면에서 카드의 스타일을 바꾸면 그 숏폼만 다시 렌더 | `docs/design/hook-title-edit.md`의 재렌더 흐름을 그대로 쓴다: `Project.edit_style`(같은 값이면 작업 없음, 다르면 `output_name` 지우고 `rendering`), 엔드포인트 하나, `frontend/contracts/editing.ts`·`ShortCard.tsx` 선택 단추 |
| 둘 다 (나중 추천) | 자동으로 정하고 결과 화면에서 바꿀 수 있다 | 위 "사용자가 고름"과 같다 |

템플릿 id는 EDL에 새로 넣지 않는다. 이미 있는 숏폼 필드 `style`이 템플릿 id다. EDL에 또 두면 두 값이 어긋날 수 있다. 템플릿을 3종 이상으로 늘릴 때 `SubtitleStyle`(`backend/apps/editing/domain/value_objects/statuses.py`), API 스키마의 `SubtitleStyleName`, 화면의 `SubtitleStyle`을 함께 늘린다.

한 가지 어긋남: 무음 숏폼은 자막이 없는데 `style`이 `highlight`라 카드에 "하이라이트"가 보인다. 이번 범위에서 고치지 않고 적어만 둔다.

## 4. 스티커 (준MVP)
상태: 구현함(2026-12-11). 그림은 Fluent Emoji(MIT). 자리는 눈 확인 뒤 `x=0.8, y=0.29, scale=0.7`(179px)로 정했다. 결과는 `docs/review-verification/worker-style-assets.md`.

추천: MVP(템플릿 2종)가 끝까지 돈 뒤에 한다. 기획서의 "범위를 줄일 때" 규칙대로 8개로 시작한다.

### 4.1 후보 (Fluent Emoji로 정함)
| 후보 | 라이선스(알려진 것) | 출처 표기 의무 | 확인 방법 |
| --- | --- | --- | --- |
| Noto Emoji 그림(googlefonts/noto-emoji) | Apache 2.0(국기 일부는 퍼블릭 도메인) | 영상 안 표기 의무 없음. 배포물에 라이선스 고지 | 저장소 `LICENSE`와 README의 이미지 라이선스 문단 |
| Fluent Emoji(microsoft/fluentui-emoji) | MIT | 영상 안 표기 의무 없음. 저작권 고지 보관 | 저장소 `LICENSE` |
| OpenMoji | CC BY-SA 4.0 | 영상마다 출처 표기 필요. ShareAlike가 결과 영상에 미치는지 불분명 | openmoji.org 라이선스 페이지 |
| Twemoji 그림 | CC BY 4.0 | 영상마다 출처 표기 필요 | 저장소 `LICENSE-GRAPHICS` |

추천 순서: Fluent Emoji 또는 Noto Emoji(영상에 출처를 붙이지 않아도 됨). OpenMoji는 결과 영상마다 표기를 넣어야 하고 BY-SA 범위가 불분명해 뒤로 미룬다. 정한 뒤 `docs/design/third-party-assets.md`에 "스티커" 표를 더하고, 받기 스크립트(`worker/scripts/fetch_models.sh`처럼 sha256 고정)와 `worker/assets/stickers/LICENSES.txt`를 둔다.

### 4.2 태그 8개(초안)
`laugh`, `clap`, `heart`, `fire`, `surprise`, `idea`, `thumbs_up`, `question`.

### 4.3 LLM이 붙일 곳 고르기
- `fun` 숏폼에만, `worker/llm/tasks.py`에 작은 단계 `pick_stickers(cues, tags)`를 더한다. 입력은 숏폼의 자막 조각 목록(번호, 글자), 출력은 `{"stickers": [{"cue": 번호, "tag": "laugh"}]}`, 숏폼마다 3개 이하.
- 자막 글자는 지금처럼 데이터로 넣고 응답은 검증한다(없는 태그·번호는 버린다). 실패하면 스티커 없이 계속한다(스티커 때문에 plan이 실패하지 않게).
- (구현 뒤 바뀜) 같은 태그가 2초 안에 다시 뜨면 하나로 잇고, 리프레이밍·세로 원본은 자막 바로 위(y 0.62, 2026-12-27 자막 띠가 980~1120이 되며 0.453)에 둔다(`docs/review-verification/worker-style-assets.md`).
- 위치는 LLM이 정하지 않는다. 고정 자리 하나(훅 띠 아래 오른쪽, 예 `x=0.8, y=0.32`)를 plan이 넣는다. 얼굴을 가릴 수 있는 문제는 렌더 결과를 보고 판단한다.
- 결과는 지금 EDL `stickers`(`tag, start, end, x, y, scale`)에 그대로 들어간다. 계약 변경 없음.

### 4.4 렌더
`worker/render/overlays.py`에 `sticker_png(tag, x, y, scale, dest)`를 더해 1080×1920 투명 캔버스에 스티커 그림을 붙인다. 그러면 `_finish`의 `overlay=0:0` 사슬을 그대로 쓴다. 모르는 태그는 render를 실패시킨다(plan이 목록 안에서만 내므로 생기면 버그다).

## 5. LUT (준MVP)
상태: 구현함(2026-12-11, 사용자 요청으로 MVP 뒤 첫 항목). 결과와 속도는 `docs/review-verification/worker-style-assets.md`.

추천: 스티커보다 먼저, 그래도 MVP 뒤에. 바뀌는 곳이 FFmpeg 필터 한 줄이고 라이선스 걱정이 없도록 .cube를 직접 만든다.

- 프리셋 3개: `warm`(빨강 조금 올림·파랑 조금 내림), `cool`(반대), `vivid`(채도 1.15배).
- 2026-12-14 바뀜(사용자 승인): .cube를 `lut3d`로 입히면 1080×1920 프레임마다 3D 보간이 38초 숏폼에서 약 10초 걸려(`docs/review-verification/worker-gpu-pc.md`) 같은 수식을 가벼운 FFmpeg 필터로 낸다. `worker/render/luts.py`의 `color_filter`: warm·cool은 채널별 1D 표 `lutrgb`(같은 거듭제곱 식), vivid는 RGB 3×3 행렬 `colorchannelmixer`(l + 1.15(c − l)). 예전 .cube와 평균 색 차이 3 이하(`worker/tests/test_luts.py`). 처음 안은 numpy로 만든 17×17×17 .cube였다.
- 받은 .cube를 쓰려면 라이선스가 적힌 것만(예: 제작자가 상업 사용과 재배포를 명시한 것) 쓰고 `docs/design/third-party-assets.md`에 줄을 더한다. 직접 만들기를 추천한다. 받은 .cube는 다시 `lut3d`라 느리다는 점을 감안한다.
- 적용 위치: `render/compose.py`에서 9:16 화면(`_frame`의 `[o0]`)을 만든 직후, 자막 덧씌우기 전에 색감 필터. 글자 색은 바뀌지 않는다. 얼굴 흐림 두 단계 경로는 `build_encode_command`에 같은 자리로 넣는다.
- 고르기: EDL `filter`(이미 있음)에 프리셋 id. plan이 `fun`이면 `warm`, `serious`면 `null`로 시작한다. 모르는 id면 render 실패. 계약 변경 없음.

## 6. 범위 추천
| 순서 | 할 일 | 검증 |
| --- | --- | --- |
| 1 (MVP, 6단계) | render가 `style`을 읽어 두 템플릿을 그린다. EDL `word_times` 추가 | 아래 6.1 |
| 2 (나중) | 결과 화면에서 스타일 바꾸기(재렌더) | 백엔드 유스케이스 테스트, 화면 타입 검사 |
| 3 (준MVP) | LUT 프리셋 3개 | 프리셋마다 프레임 색 평균이 기대 방향으로 움직임 |
| 4 (준MVP) | 스티커 8개 | 라이선스 확인 기록, 가짜 실행기 테스트 |

## 6.1 검증
- `worker/tests/test_overlays.py` 스타일(영상 없이 PNG 픽셀):
  - 하이라이트 PNG가 1080×1920 RGBA이고 `SUB_TOP` 위가 투명하다.
  - k번째 장에서 k번째 낱말 자리에 노란 바탕이 있고 다른 낱말 자리에는 없다.
  - 낱말 수만큼 장이 나오고 시각이 빈틈 없이 이어진다. 글꼴에 없는 글자(이모지)가 낱말로 세어지지 않는다.
- `worker/tests/test_render_handler.py`의 `test_hook_and_subtitles_end_before_end_card`처럼 `build_command`를 가로채 덧씌우기 목록을 본다: `full_subtitle`은 지금과 같고, `highlight`는 낱말별 구간이 나오며 안내 화면 전에서 끊긴다. `style`이 없는 옛 payload는 풀자막.
- `worker/tests/test_subtitles.py`: `word_times`가 낱말 수와 같고 시간순이며 조각 안에 있다. 고친 문장은 글자 수 비율.
- 백엔드 `backend/tests/`: `Edl`이 낱말 수가 다른 `word_times`, 조각 밖 시각, 역순을 422로 거절하고 없는 경우는 받는다.
- 눈 확인: 같은 영상 하나를 두 스타일로 렌더해(`python -m runner.local`에 스타일을 고르는 방법이 있는지 먼저 확인, 없으면 테스트용 EDL로) 1초 간격 contact sheet를 만든다. 예: `ffmpeg -i out.mp4 -vf "fps=1,scale=270:-1,tile=6x3" -frames:v 1 worker/out/styles/check/contact-highlight.png`. 낱말 칠하기가 말과 맞는지는 영상을 소리와 함께 한 번 본다.
- 속도: 60초 숏폼 하나를 두 스타일로 렌더해 걸린 시간을 `docs/review-verification/`에 적는다.
- 마지막에 `scripts/check.sh`.

## 7. 사용자가 정할 것
1. 하이라이트의 뜻: 모든 자막에 낱말 카라오케 효과 / 기획서 원문처럼 하이라이트 구간에만 효과 자막(나머지는 자막 없음)? 추천: 모든 자막 + 카라오케.
2. EDL에 `word_times`를 더하는 계약 변경을 해도 되나(아니면 글자 수 비율로 추정)? 추천: 더한다.
3. 사용자가 결과 화면에서 스타일을 바꾸게 할까? 추천: MVP는 자동만, 템플릿 2종이 렌더된 뒤 재렌더 흐름으로 더한다.
4. 스티커·LUT를 할까, 한다면 무엇으로? 추천: 둘 다 MVP 뒤. LUT 먼저(직접 만든 .cube 3개), 스티커는 8개, Fluent Emoji(MIT) 또는 Noto Emoji(Apache 2.0)로 라이선스를 확인한 뒤.
